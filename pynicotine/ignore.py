import os
import subprocess

from pathspec import GitIgnoreSpec


class GitIgnoreMatcher:
    """Match filesystem paths against hierarchical Git ignore rules."""

    def __init__(self):
        self._rules_cache = {}
        self._global_excludes_path = self._get_global_excludes_path()

    def _load_spec(self, ignore_path):
        """Load and cache a Git ignore specification."""

        cache_key = os.path.normcase(ignore_path)

        try:
            file_stat = os.stat(ignore_path)
        except OSError:
            self._rules_cache.pop(cache_key, None)
            return None

        signature = (file_stat.st_mtime_ns, file_stat.st_size)
        cached = self._rules_cache.get(cache_key)

        if cached is not None and cached[0] == signature:
            return cached[1]

        try:
            with open(ignore_path, encoding="utf-8",
                      errors="replace") as ignore_file:
                spec = GitIgnoreSpec.from_lines(ignore_file)

        except OSError:
            self._rules_cache.pop(cache_key, None)
            return None

        self._rules_cache[cache_key] = (signature, spec)
        return spec

    @staticmethod
    def _get_git_directory(repository_root: str) -> str | None:
        """Resolve the Git metadata directory for a repository."""

        git_path = os.path.join(repository_root, ".git")

        if os.path.isdir(git_path):
            return git_path

        if not os.path.isfile(git_path):
            return None

        try:
            with open(git_path, encoding="utf-8") as git_file:
                git_reference = git_file.readline().strip()

        except OSError:
            return None

        if not git_reference.startswith("gitdir:"):
            return None

        git_directory = git_reference[7:].strip()

        if not os.path.isabs(git_directory):
            git_directory = os.path.join(repository_root, git_directory)

        git_directory = os.path.abspath(git_directory)

        if not os.path.isdir(git_directory):
            return None

        commondir_path = os.path.join(git_directory, "commondir")

        try:
            with open(commondir_path, encoding="utf-8") as commondir_file:
                common_directory = commondir_file.readline().strip()

        except OSError:
            common_directory = None

        if common_directory:
            if not os.path.isabs(common_directory):
                common_directory = os.path.join(git_directory,
                                                common_directory)

            common_directory = os.path.abspath(common_directory)

            if os.path.isdir(common_directory):
                git_directory = common_directory

        return git_directory

    @staticmethod
    def _find_repository_root(directory: str) -> str | None:
        """Find the nearest ancestor containing a .git directory."""

        directory = os.path.abspath(directory)

        while True:
            if GitIgnoreMatcher._get_git_directory(directory) is not None:
                return directory

            parent_directory = os.path.dirname(directory)

            if parent_directory == directory:
                return None

            directory = parent_directory

    @staticmethod
    def _get_global_excludes_path() -> str:
        """Resolve the configured Git global excludes file."""

        try:
            result = subprocess.run([
                "git", "config", "--global", "--path", "--get",
                "core.excludesFile"
            ],
                                    capture_output=True,
                                    text=True,
                                    check=False,
                                    timeout=2)

        except (OSError, subprocess.TimeoutExpired):
            result = None

        if result is not None and result.returncode == 0:
            path = result.stdout.strip()

            if path:
                return os.path.abspath(os.path.expanduser(path))

        config_home = os.environ.get(
            "XDG_CONFIG_HOME", os.path.join(os.path.expanduser("~"),
                                            ".config"))

        return os.path.join(config_home, "git", "ignore")

    def load_rules(self,
                   directory: str,
                   inherited_rules: tuple | None = None) -> tuple:
        """Load applicable repository and directory ignore rules."""

        directory = os.path.abspath(directory)

        if inherited_rules is not None:
            ignore_path = os.path.join(directory, ".gitignore")
            spec = self._load_spec(ignore_path)

            if spec is None:
                return inherited_rules

            return (*inherited_rules, (directory, spec))

        repository_root = self._find_repository_root(directory)

        if repository_root is None:
            repository_root = directory

        rules = ()
        global_spec = self._load_spec(self._global_excludes_path)

        if global_spec is not None:
            rules = ((os.path.dirname(self._global_excludes_path),
                      global_spec), )

        git_directory = self._get_git_directory(repository_root)

        if git_directory is not None:
            info_exclude = os.path.join(git_directory, "info", "exclude")
            spec = self._load_spec(info_exclude)

            if spec is not None:
                rules = (*rules, (repository_root, spec))

        # Load .gitignore files from the repository root down to the
        # directory being scanned.
        current_directory = repository_root
        relative_path = os.path.relpath(directory, repository_root)

        directories = [current_directory]

        if relative_path != ".":
            for component in relative_path.split(os.sep):
                current_directory = os.path.join(current_directory, component)
                directories.append(current_directory)

        for current_directory in directories:
            ignore_path = os.path.join(current_directory, ".gitignore")
            spec = self._load_spec(ignore_path)

            if spec is not None:
                rules = (*rules, (current_directory, spec))

        return rules

    @staticmethod
    def _is_sensitive_file(path: str) -> bool:
        """Identify files that must never be shared."""

        filename = os.path.basename(path).lower()

        sensitive_names = {
            ".git-credentials",
            ".netrc",
            ".npmrc",
            ".pypirc",
            "credentials",
            "credentials.json",
            "secrets",
            "secrets.json",
        }

        sensitive_suffixes = {
            ".cer",
            ".crt",
            ".der",
            ".jks",
            ".key",
            ".keystore",
            ".p12",
            ".pem",
            ".pfx",
        }

        private_key_names = {
            "id_dsa",
            "id_ecdsa",
            "id_ed25519",
            "id_rsa",
        }

        return (filename in sensitive_names or filename in private_key_names
                or filename == ".env" or filename.startswith(".env.")
                or filename.endswith(tuple(sensitive_suffixes)))

    @staticmethod
    def is_ignored(path: str, is_dir: bool, rules: tuple) -> bool:
        """Determine whether a path is ignored by its applicable rules."""

        path = os.path.abspath(path)
        normalized_path = os.path.normcase(os.path.normpath(path))
        path_parts = normalized_path.split(os.sep)

        if ".git" in path_parts:
            return True

        if not is_dir and GitIgnoreMatcher._is_sensitive_file(path):
            return True

        ignored = False

        for base_path, spec in rules:
            normalized_base = os.path.normcase(os.path.normpath(base_path))

            try:
                if (os.path.commonpath((normalized_base, normalized_path))
                        != normalized_base):
                    continue

            except ValueError:
                continue

            relative_path = os.path.relpath(path,
                                            base_path).replace(os.sep, "/")

            if is_dir:
                relative_path += "/"

            result = spec.check_file(relative_path)

            if result.include is not None:
                ignored = result.include

        return ignored

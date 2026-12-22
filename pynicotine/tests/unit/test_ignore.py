# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import subprocess
import tempfile

from unittest import TestCase
from unittest.mock import patch

from pynicotine.ignore import GitIgnoreMatcher


class GitIgnoreMatcherTest(TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = self.temp_dir.name
        self.matcher = GitIgnoreMatcher()
        self.matcher._global_excludes_path = os.path.join(
            self.root, "global-gitignore")

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_ignore(self, directory, contents):
        with open(os.path.join(directory, ".gitignore"), "w",
                  encoding="utf-8") as file:
            file.write(contents)

    def test_find_repository_root(self):
        repository_root = os.path.join(self.root, "project")
        nested_directory = os.path.join(repository_root, "src", "components")

        os.makedirs(os.path.join(repository_root, ".git"))
        os.makedirs(nested_directory)

        self.assertEqual(self.matcher._find_repository_root(nested_directory),
                         repository_root)

    def test_find_repository_root_returns_none(self):
        self.assertIsNone(self.matcher._find_repository_root(self.root))

    def test_get_git_directory_with_commondir(self):
        repository_root = os.path.join(self.root, "worktree")
        git_directory = os.path.join(self.root, "main", ".git", "worktrees",
                                     "linked")
        common_directory = os.path.join(self.root, "main", ".git")

        os.makedirs(git_directory)
        os.makedirs(repository_root)

        with open(os.path.join(repository_root, ".git"), "w",
                  encoding="utf-8") as file:
            file.write(f"gitdir: {git_directory}\n")

        with open(os.path.join(git_directory, "commondir"),
                  "w",
                  encoding="utf-8") as file:
            file.write("../..\n")

        self.assertEqual(self.matcher._get_git_directory(repository_root),
                         common_directory)

    def test_sensitive_files_are_always_ignored(self):
        sensitive_files = (
            ".env",
            ".env.production",
            ".git-credentials",
            ".netrc",
            ".npmrc",
            ".pypirc",
            "credentials.json",
            "secrets.json",
            "id_rsa",
            "id_ed25519",
            "server.pem",
            "server.key",
            "certificate.crt",
        )

        for filename in sensitive_files:
            with self.subTest(filename=filename):
                path = os.path.join(self.root, filename)

                self.assertTrue(self.matcher.is_ignored(path, False, ()))

    def test_gitignore_negation_cannot_override_security_denylist(self):
        ignore_path = os.path.join(self.root, ".gitignore")

        with open(ignore_path, "w", encoding="utf-8") as file:
            file.write("*.pem\n")
            file.write("!server.pem\n")
            file.write("!.env\n")

        rules = self.matcher.load_rules(self.root)

        self.assertTrue(
            self.matcher.is_ignored(os.path.join(self.root, "server.pem"),
                                    False, rules))

        self.assertTrue(
            self.matcher.is_ignored(os.path.join(self.root, ".env"), False,
                                    rules))

    def test_ordinary_files_are_not_security_ignored(self):
        ordinary_files = (
            "document.txt",
            "photo.jpg",
            "project.json",
            "README.md",
        )

        for filename in ordinary_files:
            with self.subTest(filename=filename):
                path = os.path.join(self.root, filename)

                self.assertFalse(self.matcher.is_ignored(path, False, ()))

    def test_linked_worktree_repository_excludes(self):
        repository_root = os.path.join(self.root, "worktree")
        common_directory = os.path.join(self.root, "main", ".git")
        git_directory = os.path.join(common_directory, "worktrees", "linked")

        os.makedirs(os.path.join(common_directory, "info"))
        os.makedirs(git_directory)
        os.makedirs(repository_root)

        with open(os.path.join(repository_root, ".git"), "w",
                  encoding="utf-8") as file:
            file.write(f"gitdir: {git_directory}\n")

        with open(os.path.join(git_directory, "commondir"),
                  "w",
                  encoding="utf-8") as file:
            file.write("../..\n")

        with open(os.path.join(common_directory, "info", "exclude"),
                  "w",
                  encoding="utf-8") as file:
            file.write("private.txt\n")

        rules = self.matcher.load_rules(repository_root)

        self.assertTrue(
            self.matcher.is_ignored(
                os.path.join(repository_root, "private.txt"), False, rules))

    def test_find_repository_root_with_git_file(self):
        repository_root = os.path.join(self.root, "worktree")
        git_directory = os.path.join(self.root, "git-metadata")

        os.makedirs(repository_root)
        os.makedirs(git_directory)

        with open(os.path.join(repository_root, ".git"), "w",
                  encoding="utf-8") as file:
            file.write(f"gitdir: {git_directory}\n")

        self.assertEqual(self.matcher._find_repository_root(repository_root),
                         repository_root)

    def test_worktree_repository_excludes(self):
        repository_root = os.path.join(self.root, "worktree")
        git_directory = os.path.join(self.root, "git-metadata")
        info_directory = os.path.join(git_directory, "info")

        os.makedirs(repository_root)
        os.makedirs(info_directory)

        with open(os.path.join(repository_root, ".git"), "w",
                  encoding="utf-8") as file:
            file.write(f"gitdir: {git_directory}\n")

        with open(os.path.join(info_directory, "exclude"),
                  "w",
                  encoding="utf-8") as file:
            file.write("private.log\n")

        rules = self.matcher.load_rules(repository_root)

        self.assertTrue(
            self.matcher.is_ignored(
                os.path.join(repository_root, "private.log"), False, rules))
        self.assertFalse(
            self.matcher.is_ignored(
                os.path.join(repository_root, "public.log"), False, rules))

    def test_get_git_directory_with_relative_git_file(self):
        repository_root = os.path.join(self.root, "worktree")
        git_directory = os.path.join(repository_root, "metadata")

        os.makedirs(repository_root)
        os.makedirs(git_directory)

        with open(os.path.join(repository_root, ".git"), "w",
                  encoding="utf-8") as file:
            file.write("gitdir: metadata\n")

        self.assertEqual(self.matcher._get_git_directory(repository_root),
                         git_directory)

    def test_nested_shared_directory_loads_repository_rules(self):
        repository_root = os.path.join(self.root, "project")
        shared_directory = os.path.join(repository_root, "src")

        os.makedirs(os.path.join(repository_root, ".git", "info"))
        os.makedirs(shared_directory)

        with open(os.path.join(repository_root, ".git", "info", "exclude"),
                  "w",
                  encoding="utf-8") as file:
            file.write("private.log\n")

        self.write_ignore(repository_root, "*.tmp\n")
        self.write_ignore(shared_directory, "!keep.tmp\n")

        rules = self.matcher.load_rules(shared_directory)

        self.assertTrue(
            self.matcher.is_ignored(
                os.path.join(shared_directory, "private.log"), False, rules))

        self.assertFalse(
            self.matcher.is_ignored(os.path.join(shared_directory, "keep.tmp"),
                                    False, rules))

        self.assertTrue(
            self.matcher.is_ignored(
                os.path.join(shared_directory, "other.tmp"), False, rules))

    def test_configured_global_excludes_path(self):
        configured_path = os.path.join(self.root, "custom-ignore")

        result = subprocess.CompletedProcess(args=[],
                                             returncode=0,
                                             stdout=configured_path + "\n",
                                             stderr="")

        with patch("pynicotine.ignore.subprocess.run", return_value=result):
            path = GitIgnoreMatcher._get_global_excludes_path()

        self.assertEqual(path, configured_path)

    def test_global_excludes_xdg_fallback(self):
        config_home = os.path.join(self.root, "config")

        with patch("pynicotine.ignore.subprocess.run",
                   side_effect=FileNotFoundError):
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": config_home}):
                path = GitIgnoreMatcher._get_global_excludes_path()

        self.assertEqual(path, os.path.join(config_home, "git", "ignore"))

    def test_global_excludes_are_overridden_by_gitignore(self):
        global_ignore = os.path.join(self.root, "global-ignore")
        os.makedirs(os.path.dirname(global_ignore), exist_ok=True)

        with open(global_ignore, "w", encoding="utf-8") as file:
            file.write("private.log\n")

        self.matcher._global_excludes_path = global_ignore
        self.write_ignore(self.root, "!private.log\n")

        rules = self.matcher.load_rules(self.root)

        self.assertFalse(
            self.matcher.is_ignored(os.path.join(self.root, "private.log"),
                                    False, rules))

    def test_root_ignore_rules(self):
        self.write_ignore(self.root, "*.log\n!keep.log\n")

        rules = self.matcher.load_rules(self.root)

        self.assertTrue(
            self.matcher.is_ignored(os.path.join(self.root, "error.log"),
                                    False, rules))
        self.assertFalse(
            self.matcher.is_ignored(os.path.join(self.root, "keep.log"), False,
                                    rules))
        self.assertFalse(
            self.matcher.is_ignored(os.path.join(self.root, "document.txt"),
                                    False, rules))

    def test_empty_inherited_rules_are_not_reloaded(self):
        nested = os.path.join(self.root, "nested")
        os.makedirs(nested)

        with patch.object(GitIgnoreMatcher,
                          "_find_repository_root",
                          wraps=self.matcher._find_repository_root
                          ) as find_repository_root:

            root_rules = self.matcher.load_rules(self.root)
            nested_rules = self.matcher.load_rules(nested, root_rules)

            self.assertEqual(root_rules, ())
            self.assertEqual(nested_rules, ())
            find_repository_root.assert_called_once()

    def test_nested_ignore_rules(self):
        nested = os.path.join(self.root, "source")
        os.makedirs(nested)

        self.write_ignore(self.root, "*.log\n")
        self.write_ignore(nested, "!debug.log\n")

        root_rules = self.matcher.load_rules(self.root)
        nested_rules = self.matcher.load_rules(nested, root_rules)

        self.assertTrue(
            self.matcher.is_ignored(os.path.join(self.root, "error.log"),
                                    False, root_rules))
        self.assertFalse(
            self.matcher.is_ignored(os.path.join(nested, "debug.log"), False,
                                    nested_rules))
        self.assertTrue(
            self.matcher.is_ignored(os.path.join(nested, "error.log"), False,
                                    nested_rules))

    def test_ignored_directory(self):
        self.write_ignore(self.root, "build/\n")

        rules = self.matcher.load_rules(self.root)

        self.assertTrue(
            self.matcher.is_ignored(os.path.join(self.root, "build"), True,
                                    rules))

    def test_git_metadata_always_ignored(self):
        self.write_ignore(self.root, "!.git/\n!.git/**\n")

        rules = self.matcher.load_rules(self.root)

        self.assertTrue(
            self.matcher.is_ignored(os.path.join(self.root, ".git", "config"),
                                    False, rules))

    def test_nested_rules_do_not_affect_siblings(self):
        nested = os.path.join(self.root, "source")
        sibling = os.path.join(self.root, "documents")
        os.makedirs(nested)
        os.makedirs(sibling)

        self.write_ignore(nested, "*.log\n")

        root_rules = self.matcher.load_rules(self.root)
        nested_rules = self.matcher.load_rules(nested, root_rules)

        self.assertTrue(
            self.matcher.is_ignored(os.path.join(nested, "debug.log"), False,
                                    nested_rules))
        self.assertFalse(
            self.matcher.is_ignored(os.path.join(sibling, "debug.log"), False,
                                    root_rules))

    def test_ignore_rules_are_cached(self):
        self.write_ignore(self.root, "*.log\n")

        matcher = GitIgnoreMatcher()

        first_rules = matcher.load_rules(self.root)
        second_rules = matcher.load_rules(self.root)

        self.assertIs(first_rules[-1][1], second_rules[-1][1])

    def test_ignore_rules_cache_invalidates_when_file_changes(self):
        self.write_ignore(self.root, "*.log\n")

        matcher = GitIgnoreMatcher()
        first_rules = matcher.load_rules(self.root)
        first_spec = first_rules[-1][1]

        self.write_ignore(self.root, "*.tmp\n")

        second_rules = matcher.load_rules(self.root)
        second_spec = second_rules[-1][1]

        self.assertIsNot(first_spec, second_spec)
        self.assertTrue(
            matcher.is_ignored(os.path.join(self.root, "file.tmp"), False,
                               second_rules))
        self.assertFalse(
            matcher.is_ignored(os.path.join(self.root, "file.log"), False,
                               second_rules))

    def test_repository_exclude_rules(self):
        info_directory = os.path.join(self.root, ".git", "info")
        os.makedirs(info_directory)

        exclude_path = os.path.join(info_directory, "exclude")

        with open(exclude_path, "w", encoding="utf-8") as file:
            file.write("private.log\n")

        rules = self.matcher.load_rules(self.root)

        self.assertTrue(
            self.matcher.is_ignored(os.path.join(self.root, "private.log"),
                                    False, rules))

        self.assertFalse(
            self.matcher.is_ignored(os.path.join(self.root, "public.log"),
                                    False, rules))

    def test_gitignore_overrides_repository_excludes(self):
        info_directory = os.path.join(self.root, ".git", "info")
        os.makedirs(info_directory)

        with open(os.path.join(info_directory, "exclude"),
                  "w",
                  encoding="utf-8") as file:
            file.write("private.log\n")

        self.write_ignore(self.root, "!private.log\n")

        rules = self.matcher.load_rules(self.root)

        self.assertFalse(
            self.matcher.is_ignored(os.path.join(self.root, "private.log"),
                                    False, rules))

# SPDX-FileCopyrightText: 2020-2025 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import shutil
import struct
import wave

from unittest import TestCase

from pynicotine.config import config
from pynicotine.core import core

CURRENT_FOLDER_PATH = os.path.dirname(os.path.realpath(__file__))
DATA_FOLDER_PATH = os.path.join(CURRENT_FOLDER_PATH, "temp_data")
SHARES_FOLDER_PATH = os.path.join(CURRENT_FOLDER_PATH, ".sharedfiles")
BUDDY_SHARES_FOLDER_PATH = os.path.join(CURRENT_FOLDER_PATH,
                                        ".sharedbuddyfiles")
TRUSTED_SHARES_FOLDER_PATH = os.path.join(CURRENT_FOLDER_PATH,
                                          ".sharedtrustedfiles")
INVALID_SHARES_FOLDER_PATH = os.path.join(CURRENT_FOLDER_PATH,
                                          ".sharedinvalidfiles")
AUDIO_FILES = ((SHARES_FOLDER_PATH, "audiofile.wav",
                50000), (BUDDY_SHARES_FOLDER_PATH, "audiofile2.wav", 150000),
               (TRUSTED_SHARES_FOLDER_PATH, "audiofile3.wav", 200000))


class SharesTest(TestCase):

    def setUp(self):

        config.set_data_folder(DATA_FOLDER_PATH)
        config.set_config_file(os.path.join(DATA_FOLDER_PATH, "temp_config"))

        core.init_components(enabled_components={"shares"})

        # Prevent the repository's .gitignore rules from affecting test shares.
        with open(os.path.join(SHARES_FOLDER_PATH, ".gitignore"),
                  "w",
                  encoding="utf-8") as file:
            file.write("!*.wav\n")

        for folder_path in (SHARES_FOLDER_PATH, BUDDY_SHARES_FOLDER_PATH,
                            TRUSTED_SHARES_FOLDER_PATH):
            ignore_file_path = os.path.join(folder_path, ".gitignore")

            with open(ignore_file_path, "w", encoding="utf-8") as file:
                file.write("!*.wav\n")

            self.addCleanup(lambda path=ignore_file_path: os.path.exists(path)
                            and os.remove(path))

        # Prepare shares
        config.sections["transfers"]["shared"] = [
            ("Shares", SHARES_FOLDER_PATH,
             "junk"),  # Superfluous item in tuple
            ("invalid", os.path.join(SHARES_FOLDER_PATH, "folder2")
             )  # Resharing subfolder from previous share
        ]
        config.sections["transfers"]["buddyshared"] = [
            ("Secrets", BUDDY_SHARES_FOLDER_PATH),
            ("invalid2", os.path.join(
                BUDDY_SHARES_FOLDER_PATH,
                "buddies")),  # Resharing subfolder from previous share
            ("invalid3",
             os.path.join(BUDDY_SHARES_FOLDER_PATH, "something2",
                          "nothing2")),  # File instead of folder
            ("Shares", INVALID_SHARES_FOLDER_PATH)  # Duplicate virtual name
        ]
        config.sections["transfers"]["trustedshared"] = [
            ("invalid4", SHARES_FOLDER_PATH),  # Resharing public folder
            ("Trusted", TRUSTED_SHARES_FOLDER_PATH)
        ]

        # Prepare audio files
        for folder_path, basename, num_frames in AUDIO_FILES:
            with wave.open(os.path.join(folder_path, basename),
                           "wb") as audio_file:
                # pylint: disable=no-member
                audio_file.setnchannels(1)
                audio_file.setsampwidth(2)
                audio_file.setframerate(44100)
                audio_file.writeframes(struct.pack("h", 0) * num_frames)

            self.addCleanup(os.remove, os.path.join(folder_path, basename))

        # Rescan shares
        core.shares.rescan_shares(rebuild=True, use_thread=False)
        core.shares.load_shares(core.shares.share_dbs,
                                core.shares.share_db_paths)

    def tearDown(self):
        core.quit()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH)

    def test_shares_scan(self):
        """Test a full shares scan."""

        # Verify that modification times were saved
        public_mtimes = list(core.shares.share_dbs["public_mtimes"])
        buddy_mtimes = list(core.shares.share_dbs["buddy_mtimes"])
        trusted_mtimes = list(core.shares.share_dbs["trusted_mtimes"])

        self.assertIn(os.path.join(SHARES_FOLDER_PATH, "dummy_file"),
                      public_mtimes)
        self.assertIn(os.path.join(SHARES_FOLDER_PATH, "audiofile.wav"),
                      public_mtimes)
        self.assertIn(os.path.join(BUDDY_SHARES_FOLDER_PATH, "audiofile2.wav"),
                      buddy_mtimes)
        self.assertIn(
            os.path.join(BUDDY_SHARES_FOLDER_PATH, "something2", "nothing2"),
            buddy_mtimes)
        self.assertIn(
            os.path.join(TRUSTED_SHARES_FOLDER_PATH, "audiofile3.wav"),
            trusted_mtimes)
        self.assertIn(
            os.path.join(TRUSTED_SHARES_FOLDER_PATH, "folder", "folder2",
                         "folder3", "folder4", "nothing"), trusted_mtimes)

        # Verify that shared files were added
        public_files = core.shares.share_dbs["public_files"]
        buddy_files = core.shares.share_dbs["buddy_files"]
        trusted_files = core.shares.share_dbs["trusted_files"]

        self.assertEqual(
            public_files[os.path.join(SHARES_FOLDER_PATH, "dummy_file")],
            ["Shares\\dummy_file", 0, None, None])
        self.assertEqual(
            public_files[os.path.join(SHARES_FOLDER_PATH, "audiofile.wav")],
            ["Shares\\audiofile.wav", 100044, (706, 0, 44100, 16), 1])
        self.assertEqual(
            buddy_files[os.path.join(BUDDY_SHARES_FOLDER_PATH,
                                     "audiofile2.wav")],
            ["Secrets\\audiofile2.wav", 300044, (706, 0, 44100, 16), 3])
        self.assertEqual(
            buddy_files[os.path.join(BUDDY_SHARES_FOLDER_PATH, "something2",
                                     "nothing2")],
            ["Secrets\\something2\\nothing2", 0, None, None])
        self.assertEqual(
            trusted_files[os.path.join(TRUSTED_SHARES_FOLDER_PATH,
                                       "audiofile3.wav")],
            ["Trusted\\audiofile3.wav", 400044, (706, 0, 44100, 16), 4])

        # Verify that expected folders are empty
        self.assertEqual(
            core.shares.share_dbs["public_streams"]["Shares\\folder2"],
            b"\x00\x00\x00\x00")
        self.assertEqual(
            core.shares.share_dbs["buddy_streams"]["Secrets\\folder3"],
            b"\x00\x00\x00\x00")
        self.assertEqual(
            core.shares.share_dbs["trusted_streams"]
            ["Trusted\\folder\\folder2"], b"\x00\x00\x00\x00")

        word_index = core.shares.share_dbs["words"]

        # Verify that search index was updated
        audiofile_indexes = list(word_index["audiofile"])
        audiofile2_indexes = list(word_index["audiofile2"])
        audiofile3_indexes = list(word_index["audiofile3"])
        wav_indexes = list(word_index["wav"])

        self.assertEqual(
            set(word_index), {
                "wav", "folder2", "nothing2", "trusted", "nothing", "folder3",
                "dummy", "test", "file3", "folder", "file", "folder4",
                "secrets", "test2", "something", "something2", "file2",
                "audiofile", "somefile", "audiofile2", "txt", "folder1",
                "buddies", "audiofile3", "shares"
            })

        self.assertEqual(len(audiofile_indexes), 1)
        self.assertEqual(len(audiofile2_indexes), 1)
        self.assertEqual(len(audiofile3_indexes), 1)
        self.assertEqual(len(wav_indexes), 3)

        # File ID associated with word "wav" should return our audiofile files
        self.assertIn(wav_indexes[0], audiofile_indexes)
        self.assertIn(wav_indexes[1], audiofile2_indexes)
        self.assertIn(wav_indexes[2], audiofile3_indexes)
        self.assertEqual(
            core.shares.share_dbs["public_files"][core.shares.file_path_index[
                wav_indexes[0]]][0], "Shares\\audiofile.wav")
        self.assertEqual(
            core.shares.share_dbs["buddy_files"][core.shares.file_path_index[
                wav_indexes[1]]][0], "Secrets\\audiofile2.wav")
        self.assertEqual(
            core.shares.share_dbs["trusted_files"][core.shares.file_path_index[
                wav_indexes[2]]][0], "Trusted\\audiofile3.wav")

    def test_hidden_file_folder_scan(self):
        """Test that hidden files and folders are excluded."""

        # Check modification times
        public_mtimes = list(core.shares.share_dbs["public_mtimes"])
        buddy_mtimes = list(core.shares.share_dbs["buddy_mtimes"])
        trusted_mtimes = list(core.shares.share_dbs["trusted_mtimes"])

        self.assertNotIn(os.path.join(SHARES_FOLDER_PATH, ".abc", "nothing"),
                         public_mtimes)
        self.assertNotIn(os.path.join(SHARES_FOLDER_PATH, ".xyz", "nothing"),
                         public_mtimes)
        self.assertIn(os.path.join(SHARES_FOLDER_PATH, "folder1", "nothing"),
                      public_mtimes)
        self.assertIn(
            os.path.join(SHARES_FOLDER_PATH, "folder2", "test", "nothing"),
            public_mtimes)
        self.assertNotIn(
            os.path.join(SHARES_FOLDER_PATH, "folder2", ".poof", "nothing"),
            public_mtimes)
        self.assertIn(
            os.path.join(SHARES_FOLDER_PATH, "folder2", "test", "nothing"),
            public_mtimes)
        self.assertIn(os.path.join(SHARES_FOLDER_PATH, "something", "nothing"),
                      public_mtimes)

        self.assertNotIn(
            os.path.join(BUDDY_SHARES_FOLDER_PATH, "folder3", ".poof2",
                         "nothing2"), buddy_mtimes)
        self.assertIn(
            os.path.join(BUDDY_SHARES_FOLDER_PATH, "folder3", "test2",
                         "nothing2"), buddy_mtimes)
        self.assertNotIn(os.path.join(INVALID_SHARES_FOLDER_PATH, "file.txt"),
                         buddy_mtimes)

        self.assertNotIn(
            os.path.join(TRUSTED_SHARES_FOLDER_PATH, ".hidden_folder",
                         "nothing"), trusted_mtimes)
        self.assertIn(
            os.path.join(TRUSTED_SHARES_FOLDER_PATH, "folder", "folder2",
                         "folder3", "folder4", "nothing"), trusted_mtimes)

        # Check file data
        public_files = core.shares.share_dbs["public_files"]
        buddy_files = core.shares.share_dbs["buddy_files"]
        trusted_files = core.shares.share_dbs["trusted_files"]

        self.assertNotIn(os.path.join(SHARES_FOLDER_PATH, ".abc_file"),
                         public_files)
        self.assertNotIn(os.path.join(SHARES_FOLDER_PATH, ".hidden_file"),
                         public_files)
        self.assertNotIn(os.path.join(SHARES_FOLDER_PATH, ".xyz_file"),
                         public_files)
        self.assertIn(os.path.join(SHARES_FOLDER_PATH, "dummy_file"),
                      public_files)
        self.assertEqual(len(public_files), 5)

        self.assertNotIn(os.path.join(BUDDY_SHARES_FOLDER_PATH, ".uvw_file"),
                         buddy_files)
        self.assertIn(os.path.join(BUDDY_SHARES_FOLDER_PATH, "dummy_file2"),
                      buddy_files)
        self.assertEqual(len(buddy_files), 6)

        self.assertNotIn(
            os.path.join(TRUSTED_SHARES_FOLDER_PATH, ".hidden_folder",
                         "nothing"), trusted_files)
        self.assertIn(os.path.join(TRUSTED_SHARES_FOLDER_PATH, "dummy_file3"),
                      trusted_files)
        self.assertEqual(len(trusted_files), 3)

    def test_gitignore_scan_and_rescan(self):
        """Test that Git-ignored files and folders are excluded and restored."""

        ignored_file = os.path.join(SHARES_FOLDER_PATH, "gitignoreprobe.txt")
        ignored_folder = os.path.join(SHARES_FOLDER_PATH, "gitignorefolder")
        nested_file = os.path.join(ignored_folder, "nestedprobe.txt")
        ignore_file = os.path.join(SHARES_FOLDER_PATH, ".gitignore")

        os.makedirs(ignored_folder, exist_ok=True)

        with open(ignored_file, "w", encoding="utf-8") as file:
            file.write("ignored file")

        with open(nested_file, "w", encoding="utf-8") as file:
            file.write("ignored nested file")

        with open(ignore_file, "w", encoding="utf-8") as file:
            file.write("gitignoreprobe.txt\ngitignorefolder/\n")

        # Clean up in reverse dependency order.
        self.addCleanup(os.remove, ignore_file)
        self.addCleanup(os.rmdir, ignored_folder)
        self.addCleanup(os.remove, nested_file)
        self.addCleanup(os.remove, ignored_file)

        core.shares.rescan_shares(rebuild=True, use_thread=False)
        core.shares.load_shares(core.shares.share_dbs,
                                core.shares.share_db_paths)

        public_files = core.shares.share_dbs["public_files"]
        public_mtimes = core.shares.share_dbs["public_mtimes"]
        public_streams = core.shares.share_dbs["public_streams"]
        word_index = core.shares.share_dbs["words"]
        lowercase_paths = core.shares.share_dbs["lowercase_paths"]

        self.assertNotIn(ignored_file, public_files)
        self.assertNotIn(nested_file, public_files)
        self.assertNotIn(ignored_file, public_mtimes)
        self.assertNotIn(nested_file, public_mtimes)

        self.assertNotIn("Shares\\gitignorefolder", public_streams)
        self.assertNotIn("gitignoreprobe", word_index)
        self.assertNotIn("nestedprobe", word_index)
        self.assertNotIn("gitignorefolder", word_index)

        self.assertNotIn("gitignoreprobe.txt",
                         lowercase_paths.get("shares", {}))
        self.assertNotIn("nestedprobe.txt",
                         lowercase_paths.get("shares\\gitignorefolder", {}))

        # Remove ignore rules and verify that a subsequent scan restores the entries.
        with open(ignore_file, "w", encoding="utf-8") as file:
            file.write("")

        core.shares.rescan_shares(rebuild=True, use_thread=False)
        core.shares.load_shares(core.shares.share_dbs,
                                core.shares.share_db_paths)

        public_files = core.shares.share_dbs["public_files"]
        public_mtimes = core.shares.share_dbs["public_mtimes"]
        public_streams = core.shares.share_dbs["public_streams"]
        word_index = core.shares.share_dbs["words"]
        lowercase_paths = core.shares.share_dbs["lowercase_paths"]

        self.assertIn(ignored_file, public_files)
        self.assertIn(nested_file, public_files)
        self.assertIn(ignored_file, public_mtimes)
        self.assertIn(nested_file, public_mtimes)

        self.assertIn("Shares\\gitignorefolder", public_streams)
        self.assertIn("gitignoreprobe", word_index)
        self.assertIn("nestedprobe", word_index)
        self.assertIn("gitignorefolder", word_index)

        self.assertIn("gitignoreprobe.txt", lowercase_paths.get("shares", {}))
        self.assertIn("nestedprobe.txt",
                      lowercase_paths.get("shares\\gitignorefolder", {}))

    def test_sensitive_files_are_excluded_from_shares(self):
        filenames = (
            ".env",
            "id_rsa",
            "credentials.json",
            "ordinary-security-probe.txt",
        )

        file_paths = {
            filename: os.path.join(SHARES_FOLDER_PATH, filename)
            for filename in filenames
        }

        ignore_file = os.path.join(SHARES_FOLDER_PATH, ".gitignore")

        for filename, path in file_paths.items():
            with open(path, "w", encoding="utf-8") as file:
                file.write(f"test content for {filename}")

            self.addCleanup(os.remove, path)

        with open(ignore_file, "w", encoding="utf-8") as file:
            file.write("*.json\n")
            file.write("*.env\n")
            file.write("id_rsa\n")
            file.write("!.env\n")
            file.write("!id_rsa\n")
            file.write("!credentials.json\n")

        self.addCleanup(os.remove, ignore_file)

        core.shares.rescan_shares(rebuild=True, use_thread=False)
        core.shares.load_shares(core.shares.share_dbs,
                                core.shares.share_db_paths)

        public_files = core.shares.share_dbs["public_files"]
        public_mtimes = core.shares.share_dbs["public_mtimes"]
        word_index = core.shares.share_dbs["words"]

        for filename in filenames[:-1]:
            path = file_paths[filename]

            self.assertNotIn(path, public_files)
            self.assertNotIn(path, public_mtimes)

        ordinary_file = file_paths["ordinary-security-probe.txt"]

        self.assertIn(ordinary_file, public_files)
        self.assertIn(ordinary_file, public_mtimes)

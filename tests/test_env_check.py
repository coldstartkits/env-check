import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import env_check  # noqa: E402


class EnvCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, name, text):
        path = os.path.join(self.repo, name)
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def run_tool(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = env_check.main(["env_check.py", self.repo] + list(args))
        return code, out.getvalue(), err.getvalue()

    def scan(self, ignore=()):
        return env_check.scan(self.repo, os.path.join(self.repo, ".env.example"), ignore)


class Agreement(EnvCase):
    def test_matching_lists_exit_zero(self):
        self.write(".env.example", "PORT=8000\nDATABASE_URL=postgres://x\n")
        self.write("src/app.py", "import os\nos.environ['PORT']\nos.getenv('DATABASE_URL')\n")
        code, out, _ = self.run_tool()
        self.assertEqual(code, 0)
        self.assertIn("They agree", out)

    def test_missing_variable_is_reported_with_where_it_is_read(self):
        self.write(".env.example", "PORT=8000\n")
        self.write("src/app.py", "import os\nos.environ['DATABASE_URL']\n")
        result = self.scan()
        self.assertEqual([row["name"] for row in result["missing"]], ["DATABASE_URL"])
        self.assertEqual(result["missing"][0]["sites"], ["src/app.py:2"])

    def test_declared_but_unread_is_reported(self):
        self.write(".env.example", "PORT=8000\nLEGACY_TOKEN=x\n")
        self.write("src/app.py", "import os\nos.environ['PORT']\n")
        result = self.scan()
        self.assertEqual(result["unused"], ["LEGACY_TOKEN"])

    def test_drift_exits_one(self):
        self.write(".env.example", "PORT=8000\n")
        self.write("src/app.py", "import os\nos.environ['OTHER']\n")
        code, out, _ = self.run_tool()
        self.assertEqual(code, 1)
        self.assertIn("OTHER", out)


class Languages(EnvCase):
    def test_javascript_dot_and_bracket_access(self):
        self.write(".env.example", "PORT=1\n")
        self.write("web.js", "process.env.API_KEY;\nprocess.env['OTHER_KEY'];\n")
        names = [row["name"] for row in self.scan()["missing"]]
        self.assertEqual(names, ["API_KEY", "OTHER_KEY"])

    def test_go_getenv(self):
        self.write(".env.example", "PORT=1\n")
        self.write("main.go", 'package main\nfunc f() { os.Getenv("GO_KEY") }\n')
        self.assertEqual([row["name"] for row in self.scan()["missing"]], ["GO_KEY"])

    def test_ruby_env(self):
        self.write(".env.example", "PORT=1\n")
        self.write("app.rb", 'key = ENV["RUBY_KEY"]\nother = ENV.fetch("FETCHED")\n')
        names = [row["name"] for row in self.scan()["missing"]]
        self.assertEqual(names, ["FETCHED", "RUBY_KEY"])

    def test_java_getenv(self):
        self.write(".env.example", "PORT=1\n")
        self.write("App.java", 'class App { String k = System.getenv("JAVA_KEY"); }\n')
        self.assertEqual([row["name"] for row in self.scan()["missing"]], ["JAVA_KEY"])

    def test_unknown_file_types_are_ignored(self):
        self.write(".env.example", "PORT=1\n")
        self.write("notes.md", "os.environ['NOT_CODE']\n")
        self.assertEqual(self.scan()["missing"], [])


class EnvFile(EnvCase):
    def test_comments_blanks_and_export_are_parsed(self):
        self.write(".env.example", "# a comment\n\nPORT=8000\nexport SENTRY_DSN=\n  SPACED = 1\n")
        declared = env_check.read_env_file(os.path.join(self.repo, ".env.example"))
        self.assertEqual(declared, ["PORT", "SENTRY_DSN", "SPACED"])

    def test_quoted_values_keep_the_name_only(self):
        self.write(".env.example", 'TOKEN="a=b=c"\n')
        self.assertEqual(env_check.read_env_file(os.path.join(self.repo, ".env.example")),
                         ["TOKEN"])

    def test_no_env_file_is_an_error(self):
        self.write("src/app.py", "import os\nos.environ['X']\n")
        code, _, err = self.run_tool()
        self.assertEqual(code, 2)
        self.assertIn("no .env.example", err)

    def test_another_env_file_can_be_named(self):
        self.write(".env.sample", "PORT=1\n")
        self.write("src/app.py", "import os\nos.environ['PORT']\n")
        code, out, _ = self.run_tool("--env-file", ".env.sample")
        self.assertEqual(code, 0)
        self.assertIn(".env.sample", out)

    def test_a_sample_file_is_found_when_example_is_absent(self):
        self.write(".env.sample", "PORT=1\n")
        self.write("src/app.py", "import os\nos.environ['PORT']\n")
        code, _, _ = self.run_tool()
        self.assertEqual(code, 0)


class Dynamic(EnvCase):
    def test_computed_name_is_flagged_and_not_called_missing(self):
        self.write(".env.example", "PORT=1\n")
        self.write("src/app.py", "import os\nname = os.environ[os.environ.get('ENV_KEY_NAME')]\n")
        result = self.scan()
        self.assertEqual(result["dynamic"], ["src/app.py:2"])
        self.assertEqual([row["name"] for row in result["missing"]], ["ENV_KEY_NAME"])

    def test_plain_dict_access_is_not_dynamic(self):
        self.write(".env.example", "PORT=1\n")
        self.write("src/app.py", "import os\nos.environ['PORT']\n")
        self.assertEqual(self.scan()["dynamic"], [])


class Filtering(EnvCase):
    def test_ignore_removes_a_name_from_both_lists(self):
        self.write(".env.example", "CI=1\n")
        self.write("src/app.py", "print('nothing here')\n")
        self.assertEqual(self.scan()["unused"], ["CI"])
        self.assertEqual(self.scan(ignore=["CI"])["unused"], [])

    def test_ignore_removes_a_missing_name(self):
        self.write(".env.example", "PORT=1\n")
        self.write("src/app.py", "import os\nos.getenv('CI')\n")
        self.assertEqual(len(self.scan()["missing"]), 1)
        self.assertEqual(self.scan(ignore=["CI"])["missing"], [])

    def test_junk_folders_are_skipped(self):
        self.write(".env.example", "PORT=1\n")
        self.write("node_modules/pkg/index.js", "process.env.VENDORED;\n")
        self.write(".git/hooks/x.js", "process.env.GIT_HOOK;\n")
        self.assertEqual(self.scan()["missing"], [])

    def test_binary_suffixes_are_skipped(self):
        self.write(".env.example", "PORT=1\n")
        self.write("image.png", "process.env.NOT_REAL")
        self.assertEqual(self.scan()["missing"], [])

    def test_many_sites_are_summarised(self):
        self.write(".env.example", "PORT=1\n")
        self.write("src/a.py", "import os\nos.environ['KEY']\n")
        self.write("src/b.py", "import os\nos.environ['KEY']\n")
        self.write("src/c.py", "import os\nos.environ['KEY']\n")
        self.write("src/d.py", "import os\nos.environ['KEY']\n")
        sites = self.scan()["missing"][0]["sites"]
        self.assertEqual(len(sites), 4)
        self.assertEqual(sites[-1], "and 1 more")


class ARealProject(EnvCase):
    """One project shaped like the ones this is pointed at.

    Every idiom has its own test and both directions are covered, which proves
    the patterns. This is the other question: pointed at a small project with
    two source directories, a Windows line ending, a comment, an export and a
    quoted value, does it name the right two things and stay quiet about the
    rest?
    """

    def test_a_small_project_with_both_kinds_of_drift(self):
        # Written with \r\n on purpose: an env file that has been through a
        # Windows editor is ordinary, and a parser that keeps the carriage
        # return would report every variable as missing.
        self.write(".env.example",
                   "# what this service needs\r\n"
                   "API_KEY=replace-me\r\n"
                   "export DATABASE_URL=\"postgres://localhost/app\"\r\n"
                   "UNUSED_ONE=1\r\n")
        self.write("src/settings.py", 'import os\n\nKEY = os.environ["API_KEY"]\n')
        self.write("app/main.py",
                   "import os\n\n"
                   'url = os.getenv("DATABASE_URL")\n'
                   'flag = os.environ.get("EXTRA_FLAG", "off")\n')

        code, out, err = self.run_tool()
        self.assertEqual(code, 1)
        self.assertIn("declares 3 variables", out)
        self.assertIn("EXTRA_FLAG", out)
        self.assertIn("UNUSED_ONE", out)
        # Named once each, in the right list, and the two that agree are in
        # neither list.
        self.assertEqual(out.count("EXTRA_FLAG"), 1)
        self.assertEqual(out.count("UNUSED_ONE"), 1)
        self.assertNotIn("API_KEY ", out)
        self.assertNotIn("DATABASE_URL ", out)

    def test_a_variable_with_a_default_is_still_reported(self):
        # Documented as a limit: values and defaults are out of scope, so a
        # variable the code falls back on is still one the env file does not
        # declare. This holds the documented behaviour in place, so changing it
        # has to be a decision rather than an accident.
        self.write(".env.example", "PORT=8000\n")
        self.write("src/settings.py",
                   'import os\n\nport = os.environ.get("PORT")\n'
                   'debug = os.environ.get("DEBUG", "0")\n')
        code, out, err = self.run_tool()
        self.assertEqual(code, 1)
        self.assertIn("DEBUG", out)


class Command(EnvCase):
    def test_json_has_the_documented_shape(self):
        self.write(".env.example", "OLD=x\n")
        self.write("src/app.py", "import os\nos.getenv('NEW')\n")
        code, out, _ = self.run_tool("--json")
        self.assertEqual(code, 1)
        payload = json.loads(out)
        for key in ("repo", "env_file", "declared", "files_scanned", "missing", "unused",
                    "dynamic", "counts"):
            self.assertIn(key, payload)
        self.assertEqual(payload["counts"], {"missing": 1, "unused": 1, "dynamic": 0})

    def test_not_a_folder_exits_two(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = env_check.main(["env_check.py", os.path.join(self.tmp, "nope")])
        self.assertEqual(code, 2)
        self.assertIn("not a folder", err.getvalue())

    def test_unknown_option_exits_two(self):
        code, _, err = self.run_tool("--fix-it")
        self.assertEqual(code, 2)
        self.assertIn("unknown option", err)

    def test_help_exits_zero(self):
        code, out, _ = self.run_tool("--help")
        self.assertEqual(code, 0)
        self.assertIn("env-check", out)


def count_tests(suite):
    total = 0
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            total += count_tests(item)
        else:
            total += 1
    return total


class TheReadmeCount(unittest.TestCase):
    """The number of tests in the README has to be the number this suite runs.

    It is the first number a stranger reads on the tests line. Writing it down
    and never checking it is how a page ends up claiming a count the suite has
    left behind; adding a test now fails until the README says the new number.
    """

    def test_the_readme_states_the_number_of_tests_this_suite_runs(self):
        here = os.path.dirname(os.path.abspath(__file__))
        readme = open(os.path.join(here, "..", "README.md"), encoding="utf-8").read()
        claimed = int(re.search(r"(\d+) tests\.", readme).group(1))
        self.assertEqual(count_tests(unittest.defaultTestLoader.discover(here)), claimed)


class TheDependencies(unittest.TestCase):
    """The README says "No dependencies". This checks the sentence.

    A third-party import would only show up when someone ran the tool on a
    machine without that package, which is the worst possible time to find out.
    """

    def test_it_is_one_file(self):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        modules = sorted(name for name in os.listdir(root) if name.endswith(".py"))
        self.assertEqual(modules, ["env_check.py"])

    def test_it_imports_only_the_standard_library(self):
        import ast
        import sys
        if not hasattr(sys, "stdlib_module_names"):
            self.skipTest("sys.stdlib_module_names arrived in Python 3.10")
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        tree = ast.parse(open(os.path.join(root, "env_check.py"), encoding="utf-8").read())
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module.split(".")[0])
        outside = sorted(name for name in names if name not in sys.stdlib_module_names)
        self.assertEqual(outside, [])


if __name__ == "__main__":
    unittest.main()


## v1.0.1 - 2026-12-14

The number of tests on the tests line is now checked.

Added:

- A test that reads the count out of README.md and compares it with the number of tests the suite actually runs. Writing the number down and never checking it is how a page ends up claiming a count the suite has left behind; adding a test now fails until the README says the new number. Teeth checked by adding a throwaway test and watching it fail.

- 26 tests, up from 25.

## v1.0.2 - 2026-12-14

"No dependencies" is now checked rather than stated.

Added:

- Two tests: the repository holds exactly one Python file, and every import in it is in the standard library. A third-party import would only have shown up when someone ran the tool on a machine without that package. The import check skips itself on Python before 3.10, where `sys.stdlib_module_names` does not exist, and CI runs 3.12 as well.

- 28 tests, up from 26.

## v1.0.3 - 2026-12-14

The tool is pointed at a project shaped like the ones it is used on.

Added:

- Two tests on a small project rather than a one-idiom fixture: two source directories, an env file with a comment, an `export`, a quoted value and Windows line endings, one variable read by the code and not declared, and one declared and never read. It checks both are named once each and that the two that agree appear in neither list.

- A test that holds the documented limit in place: a variable the code reads with a default is still reported as undeclared, because values and defaults are out of scope. If that ever changes it will be a decision rather than a drift.

- Teeth checked by breaking the `export` handling: the new test fails, and so does the older parser test.

- 30 tests, up from 28.

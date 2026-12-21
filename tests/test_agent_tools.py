"""Pins which mcp-hub tools the agents and the permission allow list may name.

The read tier (discover_tools, call_read) is for four agents and the allow list. The write-capable
tools (call_write, call_destructive) are in no agent and in no permissions list, so they are not
auto-allowed. Claude Code treats `mcp__<server>` and `mcp__<server>__*` as every tool on a server,
so the check is an allow-set: any `mcp__hub` entry that is not exactly a read tool fails.
"""
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTS_DIR = os.path.join(ROOT, "agents")
SETTINGS = os.path.join(ROOT, "claude", "settings.json")

DISCOVER = "mcp__hub__discover_tools"
READ = "mcp__hub__call_read"
READ_TOOLS = (DISCOVER, READ)
HUB_PREFIX = "mcp__hub"

WITH_HUB = ["scout", "reviewer", "verifier", "builder"]
WITHOUT_HUB = ["checker", "architect", "runner"]

TOOLS_KEY = re.compile(r"^tools\s*:")


def parse_tools(text, name):
    """The entries of the `tools:` line in the frontmatter of `text`; ValueError names `name`."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        raise ValueError("%s: no frontmatter" % name)
    front = []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        front.append(line)
    else:
        raise ValueError("%s: frontmatter is not closed" % name)
    keys = [i for i, line in enumerate(front) if TOOLS_KEY.match(line)]
    if not keys:
        raise ValueError("%s: no tools: key in the frontmatter" % name)
    if len(keys) > 1:
        raise ValueError("%s: more than one tools: key" % name)
    index = keys[0]
    value = front[index].split(":", 1)[1].strip()
    if not value:
        following = front[index + 1] if index + 1 < len(front) else ""
        if following.lstrip().startswith("- "):
            raise ValueError("%s: tools: is a block list, want one comma-separated line" % name)
        raise ValueError("%s: tools: has an empty value" % name)
    if value[0] in "\"'" or value[-1] in "\"'":
        raise ValueError("%s: tools: value is quoted: %s" % (name, value))
    entries = [item.strip() for item in value.split(",")]
    if any(not item for item in entries):
        raise ValueError("%s: tools: has an empty entry: %s" % (name, value))
    return entries


def agent_files():
    return sorted(
        os.path.join(AGENTS_DIR, name)
        for name in os.listdir(AGENTS_DIR)
        if name.endswith(".md")
    )


def agent_path(name):
    return os.path.join(AGENTS_DIR, name + ".md")


def agent_tools(path):
    with open(path, encoding="utf-8") as handle:
        return parse_tools(handle.read(), path)


def permissions():
    with open(SETTINGS, encoding="utf-8") as handle:
        return json.load(handle)["permissions"]


class ParserTests(unittest.TestCase):
    GOOD = "---\nname: x\ntools: Read, Bash, mcp__hub__call_read\nmodel: y\n---\nbody tools: z\n"

    def test_good_form(self):
        self.assertEqual(parse_tools(self.GOOD, "good.md"), ["Read", "Bash", "mcp__hub__call_read"])

    def test_bad_forms_raise(self):
        cases = {
            "no frontmatter": "tools: Read\n",
            "unclosed frontmatter": "---\ntools: Read\n",
            "no tools key": "---\nname: x\n---\ntools: Read\n",
            "duplicate tools key": "---\ntools: Read\ntools: Bash\n---\n",
            "empty value": "---\ntools:\nmodel: y\n---\n",
            "block list": "---\ntools:\n  - Read\n  - Bash\n---\n",
            "double quoted": '---\ntools: "Read, Bash"\n---\n',
            "single quoted": "---\ntools: 'Read, Bash'\n---\n",
            "empty entry": "---\ntools: Read,, Bash\n---\n",
            "trailing comma": "---\ntools: Read, Bash,\n---\n",
        }
        for label, text in cases.items():
            with self.subTest(form=label):
                with self.assertRaises(ValueError) as caught:
                    parse_tools(text, "bad.md")
                self.assertIn("bad.md", str(caught.exception))


class AgentToolsTests(unittest.TestCase):
    def test_agent_files_found(self):
        names = sorted(os.path.basename(path)[:-3] for path in agent_files())
        for name in WITH_HUB + WITHOUT_HUB:
            with self.subTest(agent=name):
                self.assertIn(name, names, "agents/%s.md is missing" % name)

    def test_read_agents_list_both_read_tools(self):
        for name in WITH_HUB:
            for tool in READ_TOOLS:
                with self.subTest(agent=name, tool=tool):
                    path = agent_path(name)
                    self.assertIn(tool, agent_tools(path), "%s: tools: lacks %s" % (path, tool))

    def test_every_hub_entry_in_every_agent_is_a_read_tool(self):
        for path in agent_files():
            for entry in agent_tools(path):
                if not entry.startswith(HUB_PREFIX):
                    continue
                with self.subTest(file=os.path.basename(path), entry=entry):
                    self.assertIn(entry, READ_TOOLS,
                                  "%s: tools: names %s, only %s are allowed"
                                  % (path, entry, " and ".join(READ_TOOLS)))

    def test_no_wildcard_in_any_tools_entry(self):
        for path in agent_files():
            for entry in agent_tools(path):
                with self.subTest(file=os.path.basename(path), entry=entry):
                    self.assertNotIn("*", entry, "%s: tools: entry %s has a wildcard" % (path, entry))

    def test_checker_architect_and_runner_have_no_mcp_entry(self):
        for name in WITHOUT_HUB:
            path = agent_path(name)
            with self.subTest(agent=name):
                mcp = [entry for entry in agent_tools(path) if entry.startswith("mcp__")]
                self.assertEqual(mcp, [], "%s: tools: names %s" % (path, ", ".join(mcp)))


class PermissionTests(unittest.TestCase):
    def test_allow_has_each_read_tool_once(self):
        allow = permissions()["allow"]
        for tool in READ_TOOLS:
            with self.subTest(tool=tool):
                self.assertEqual(allow.count(tool), 1,
                                 "%s: permissions.allow has %s %d times, want 1"
                                 % (SETTINGS, tool, allow.count(tool)))

    def test_every_hub_rule_is_a_read_tool_in_allow(self):
        perms = permissions()
        for key in ("allow", "ask", "deny"):
            for rule in perms.get(key, []):
                if not rule.startswith(HUB_PREFIX):
                    continue
                with self.subTest(list=key, rule=rule):
                    self.assertIn(rule, READ_TOOLS,
                                  "%s: permissions.%s has %s, only %s are allowed"
                                  % (SETTINGS, key, rule, " and ".join(READ_TOOLS)))
                    self.assertEqual(key, "allow",
                                     "%s: permissions.%s has %s, hub rules belong only in allow"
                                     % (SETTINGS, key, rule))

    def test_no_wildcard_in_any_mcp_rule(self):
        perms = permissions()
        for key in ("allow", "ask", "deny"):
            for rule in perms.get(key, []):
                if not rule.startswith("mcp__"):
                    continue
                with self.subTest(list=key, rule=rule):
                    self.assertNotIn("*", rule,
                                     "%s: permissions.%s has %s with a wildcard" % (SETTINGS, key, rule))


if __name__ == "__main__":
    unittest.main()

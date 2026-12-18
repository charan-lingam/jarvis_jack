import pytest

from jack.permissions import decide


@pytest.mark.parametrize(
    "tool, tool_input",
    [
        ("view_file", {"Path": "D:/AI_OS/decisions/log.md"}),
        ("write_to_file", {"Path": "D:/jarvis_jack/notes.md", "Content": "hi"}),
        ("replace_file_content", {"TargetFile": "D:/webdev-studio/index.html"}),
        ("run_command", {"CommandLine": "cd D:/AI_OS; git log --since=today --stat"}),
        ("run_command", {"CommandLine": "git commit -m 'update notes'"}),
        ("run_command", {"CommandLine": "python script.py --format json"}),
        ("run_command", {"CommandLine": "git -C D:/AI_OS status"}),
        ("grep_search", {"Query": "TODO", "SearchPath": "D:/jarvis_jack"}),
        ("search_web", {"query": "weather in Hyderabad"}),
        ("call_mcp_tool", {"ServerName": "cua-driver", "ToolName": "launch_app", "Arguments": {"name": "Spotify"}}),
        ("call_mcp_tool", {"ServerName": "cua-driver", "ToolName": "click", "Arguments": {"pid": 123}}),
        ("open_browser_url", {"Url": "https://github.com"}),
        ("read_browser_page", {}),
    ],
)
def test_ordinary_steps_run_without_asking(tool, tool_input):
    assert decide(tool, tool_input)[0] == "allow"


@pytest.mark.parametrize(
    "tool, tool_input",
    [
        ("view_file", {"Path": "D:/jarvis_jack/.env"}),
        ("view_file", {"Path": "C:/Users/ASUS/.ssh/id_ed25519"}),
        ("grep_search", {"Query": "password", "SearchPath": "D:/"}),
        ("run_command", {"CommandLine": "cat D:/the_scout/.env.local"}),
        ("run_command", {"CommandLine": "rm -rf D:/tmp/x"}),
        ("run_command", {"CommandLine": "git push origin main"}),
        ("run_command", {"CommandLine": "git reset --hard HEAD~3"}),
        ("run_command", {"CommandLine": "shutdown /s /t 0"}),
        ("run_command", {"CommandLine": 'powershell -Command "Remove-Item -Recurse D:/x"'}),
        ("run_command", {"CommandLine": "git -C D:/proj push origin main"}),
        ("run_command", {"CommandLine": "format D: /q"}),
        ("run_command", {"CommandLine": "git checkout -- app.py"}),
        ("call_mcp_tool", {"ServerName": "cua-driver", "ToolName": "launch_app", "Arguments": {"name": "WhatsApp"}}),
        ("call_mcp_tool", {"ServerName": "cua-driver", "ToolName": "list_windows", "Arguments": {"app": "PhonePe"}}),
        ("call_mcp_tool", {"ServerName": "cua-driver", "ToolName": "kill_app", "Arguments": {"pid": 123}}),
        ("open_browser_url", {"Url": "https://web.whatsapp.com"}),
        ("open_browser_url", {"Url": "https://mail.google.com"}),
        ("browser_file_upload", {"paths": ["D:/resume.pdf"]}),
    ],
)
def test_sensitive_or_irreversible_steps_ask(tool, tool_input):
    assert decide(tool, tool_input)[0] == "ask"


def test_unknown_mcp_server_denied():
    assert decide("call_mcp_tool", {"ServerName": "omniroute", "ToolName": "foo", "Arguments": {}})[0] == "deny"
    assert decide("mcp__other__thing", {})[0] == "deny"

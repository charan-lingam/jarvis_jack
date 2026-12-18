from jack.history import History, make_title


def test_history_save_load_list_delete(tmp_path):
    h = History(tmp_path)
    chat = h.new(session="conv-1")
    h.record(chat, {"type": "user", "text": "check status of AI_OS", "spoken": False})
    h.record(chat, {"type": "text", "text": "Clean working tree."})
    h.record(chat, {"type": "done", "seconds": 1.1, "error": None, "usage": {"total_tokens": 1500}})

    chats = h.list()
    assert len(chats) == 1
    assert chats[0]["turns"] == 1
    assert chats[0]["title"] == "check status of AI_OS"

    loaded = h.load(chat.id)
    assert loaded is not None
    assert loaded.session == "conv-1"
    assert len(loaded.messages) == 3

    assert h.delete(chat.id) is True
    assert h.list() == []


def test_make_title_truncates():
    long = "word " * 30
    t = make_title(long)
    assert len(t) <= 60
    assert t.endswith("…")

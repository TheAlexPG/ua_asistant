import asyncio
import pytest
from PIL import Image

from vox.audio.chunker import SpeechChunker
from vox.conversation import classify_short
from vox.events import EventBus, Event, EventType
from vox.vision.broker import VisualBroker
from vox.vision.frame import change_score
from vox.agents.voice_agent import _parse_delegation
from vox.memory import Memory


def _img(color):
    return Image.new("RGB", (320, 240), color)


@pytest.mark.asyncio
async def test_broker_keyframes_and_latest():
    bus = EventBus()
    broker = VisualBroker(bus, history_seconds=30)
    f1 = await broker.push(_img("white"))
    f2 = await broker.push(_img("white"))          # identical -> not keyframe
    f3 = await broker.push(_img("black"), active_app="notepad")  # changed
    assert not f2.is_keyframe
    assert f3.is_keyframe
    assert (await broker.get_latest()).id == f3.id
    keys = await broker.get_recent_keyframes()
    assert f3.id in [k.id for k in keys]
    assert change_score(_img("white"), _img("white")) == 0.0
    assert change_score(_img("white"), _img("black")) > 0.5


@pytest.mark.asyncio
async def test_event_bus_fanout():
    bus = EventBus()
    seen = []
    bus.subscribe(EventType.USER_SPEECH_FINAL, lambda ev: _collect(seen, ev))
    await bus.publish(Event(EventType.USER_SPEECH_FINAL, data={"text": "hi"}))
    await asyncio.sleep(0.05)
    assert seen and seen[0].data["text"] == "hi"


async def _collect(seen, ev):
    seen.append(ev)


def test_chunker_splits_on_punctuation_and_strips_markdown():
    c = SpeechChunker()
    chunks = c.feed("Привіт! Це **тест**. ")
    assert chunks and chunks[0] == "Привіт!"
    assert all("**" not in ch for ch in chunks)
    assert c.feed("Дивись https://example.com тут.") == []
    tail = c.flush()
    assert "https://" not in tail[0]


def test_classify_short():
    assert classify_short("Угу!") == "ack"
    assert classify_short("стоп") == "stop"
    assert classify_short("Скасуй попередню задачу") == "cancel"
    assert classify_short("а який колір?") == "utterance"


def test_parse_delegation():
    speech, task = _parse_delegation(
        '```json\n{"action":"DELEGATE","task":{"goal":"check GPU"},"speech":"Ага, зараз."}\n```')
    assert speech == "Ага, зараз."
    assert task == {"goal": "check GPU"}
    assert _parse_delegation("звичайна відповідь")[1] is None


def test_delegation_routing():
    from vox.agents.voice_agent import VoiceAgent
    # No LLM/broker needed for the pure routing predicate.
    va = VoiceAgent.__new__(VoiceAgent)
    assert va._needs_main("Подивись, скільки вільної відеопам'яті")
    assert va._needs_main("Подивись, скільки зараз вільної відеопам'яті.")
    assert not va._needs_main("Якого кольору найбільше коло?")
    assert va._needs_main("Відкрий блокнот і напиши привіт")
    assert va._needs_main("Скільки оперативної пам'яті вільно?")
    assert not va._needs_main("Привіт, як справи?")
    assert not va._needs_main("Що ти бачиш на екрані?")


def test_memory_roundtrip(tmp_path):
    m = Memory(tmp_path / "vox.db")
    m.add_message("user", "Привіт")
    m.set_preference("user_name", "Alex")
    assert m.get_preference("user_name") == "Alex"
    assert m.recent(1)[0]["text"] == "Привіт"

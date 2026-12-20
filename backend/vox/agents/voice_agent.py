"""Multimodal Voice Agent (TZ §6).

Answers simple conversational and visual questions DIRECTLY from real
images — no Glimmer involved. Delegates complex reasoning / actions to
the Main Agent, always with the original frame IDs attached.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from ..llm.base import ChatMessage, OpenAICompatibleClient
from ..llm.scheduler import VisualScheduler
from ..vision.broker import VisualBroker

VOICE_SYSTEM = """Ти — Vox, голосовий асистент користувача {user}. Говори українською, розмовною, дружньо й спокійно, як колега.
Відповідай коротко — 1-3 речення, це озвучується голосом. Без markdown, посилань і блоків коду.
Ти працюєш тільки на цьому комп'ютері: екран, програми, команди, файли. Не обіцяй телефон, повідомлення, дзвінки чи інші пристрої.
Якщо бачиш зображення — описуй тільки те, що реально видно. Якщо чогось не видно — скажи чесно.
Складні технічні задачі, дії на комп'ютері й довгі перевірки — делегуй через DELEGATE.
Ніколи не називай числа системних показників (пам'ять, температура, процесор, диск, швидкість) з голови — це завжди DELEGATE.
Ніколи не кажи, що щось виконав, поки не отримав підтвердження.
Коли користувач каже «угу/ага/так» — це підтвердження, просто продовжуй.
"""

# Deterministic delegation triggers: system metrics and computer actions
# must NEVER be answered from the Voice Agent's own knowledge (it
# hallucinates numbers). These patterns force the Main Agent path.
ACTION_HINTS = (
    "відкрий", "запусти", "натисни", "напиши", "виконай", "скопіюй",
    "перемісти", "видали", "встанови", "закрий", "зупини", "перевір скільки",
    "скільки вільної", "скільки пам'яті", "скільки оперативної", "скільки відео",
    "відеопам'ять", "оперативна пам'ять", "nvidia-smi", "процесор", "диск",
    "блокнот", "notepad", "термінал", "команд", "процес", "запустити",
    "скриншот", "зроби скрин", "файл", "папк", "браузер", "перейди на",
    "встанови", "завантаж", "очисти", "запусти", "python", "git ",
    "wifi", "вай-фай", "яскравість", "звук", "гучність", "температура",
    "gpu", "cpu", "ram", "vram",
)

# Triggers that almost always need a fresh visual look.
VISUAL_HINTS = ("бачиш", "екран", "кнопк", "це", "ось", "тут", "курсор", "помилк",
                "зображен", "картинк", "вікн", "шо там", "що там", "що зараз", "подивись",
                "подивися", "дивись", "кольор", "що змінилося", "що змінилося")


@dataclass
class VoiceResult:
    text: str
    delegated: dict | None = None   # {"goal":..., "requires_vision":..., "frame_ids":[...]}
    visual: bool = False
    frame_ids: list[str] = field(default_factory=list)


def _parse_delegation(text: str) -> tuple[str, dict | None]:
    """Model may emit a fenced ```json {"action":"DELEGATE", ...} block."""
    m = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    if not m:
        return text.strip(), None
    try:
        obj = json.loads(m.group(1))
    except json.JSONDecodeError:
        return text.strip(), None
    if obj.get("action") != "DELEGATE" or "task" not in obj:
        return text.strip(), None
    speech = obj.get("speech") or "Ага, зараз перевірю."
    return speech, obj["task"]


class VoiceAgent:
    def __init__(self, client: OpenAICompatibleClient, broker: VisualBroker,
                 scheduler: VisualScheduler, *, user_name: str = "Alex"):
        self.client = client
        self.broker = broker
        self.scheduler = scheduler
        self.history: list[ChatMessage] = []
        self.system = VOICE_SYSTEM.format(user=user_name)

    def _looks_visual(self, text: str) -> bool:
        low = text.lower()
        return any(h in low for h in VISUAL_HINTS)

    def _needs_main(self, text: str) -> bool:
        """System metrics / computer actions must go to the Main Agent.
        Stem-based: 'відеопам'яті' / 'відеопам'ять' / 'скільки зараз
        вільної' must all match."""
        low = text.lower().replace("ʼ", "'").replace("`", "'")
        if any(h in low for h in ACTION_HINTS):
            return True
        # Stems for resource metrics in any grammatical form.
        if any(s in low for s in ("пам'ят", "відеопам", "оперативн",
                                  "nvidia", "vram", "процесор", "температур")):
            return True
        # "скільки ... вільної/зайнято ... пам'яті/диску/простору"
        if "скільки" in low and any(w in low for w in ("вільн", "зайнято", "диск", "простір", "пам")):
            return True
        return False

    async def _delegate_forced(self, text: str) -> VoiceResult:
        """Deterministic delegation: ask the LLM only for a short spoken
        acknowledgment; the task itself is built from the utterance, so
        a hallucinated number or a missing DELEGATE can never leak."""
        try:
            res = await self.client.chat(
                [ChatMessage("system", self.system),
                 ChatMessage("user", f"Користувач просить: {text}\n"
                                      "Коротко підтвердь, що перевіряєш/виконуєш. 1 речення.")],
                temperature=0.5, max_tokens=80)
            speech = res.text.strip().split("\n")[0] or "Ага, зараз перевірю."
        except Exception:
            speech = "Ага, зараз перевірю."
        self.history.append(ChatMessage("user", text))
        self.history.append(ChatMessage("assistant", speech))
        return VoiceResult(text=speech, delegated={"goal": text, "priority": "normal"},
                           visual=False)

    async def _gather_images(self, text: str):
        """Latest frame + cursor crop when the question is cursor-grounded."""
        frame = await self.broker.get_latest()
        if frame is None:
            return [], []
        images, ids = [frame.resize_long_side(1280)], [frame.id]
        low = text.lower()
        if "курсор" in low or "біля" in low or "ось" in low or "ця" in low or "оця" in low:
            crop = frame.cursor_crop(320)
            if crop.size != frame.size:
                images.append(crop)
        return images, ids

    async def respond(self, text: str, *, utterance_mono: float | None = None) -> VoiceResult:
        """Handle one user utterance. Runs on the foreground scheduler lane."""
        if self._needs_main(text):
            return await self.scheduler.run_foreground(lambda: self._delegate_forced(text))

        async def _run() -> VoiceResult:
            visual = self.broker.enabled and self._looks_visual(text)
            images, frame_ids = ([], []) if not visual else await self._gather_images(text)
            prompt = text
            if visual and not images:
                prompt = text + "\n(Знімок екрана зараз недоступний — кажи чесно, що ти не бачиш екран.)"
            if visual and images:
                prompt = text + "\nЗображення: перше — весь екран, друге (якщо є) — виріз біля курсора."
            # Keep short-term dialogue context bounded (last 12 turns).
            msgs = [ChatMessage("system", self.system), *self.history[-12:],
                    ChatMessage("user", prompt)]
            if images:
                from ..llm.base import image_to_data_url
                content = [{"type": "text", "text": prompt}]
                for img in images:
                    content.append({"type": "image_url",
                                    "image_url": {"url": image_to_data_url(img)}})
                msgs[-1] = ChatMessage("user", content)
            res = await self.client.chat(msgs, temperature=0.6, max_tokens=320)
            speech, task = _parse_delegation(res.text)
            if task is not None and visual:
                task.setdefault("requires_vision", True)
                task.setdefault("frame_ids", frame_ids)
            self.history.append(ChatMessage("user", text))
            self.history.append(ChatMessage("assistant", speech))
            return VoiceResult(text=speech, delegated=task, visual=visual, frame_ids=frame_ids)

        return await self.scheduler.run_foreground(_run)

    last_observation: str | None = None

    def background_observe(self) -> None:
        """Fire-and-forget background awareness via the scheduler's
        background lane (latest-frame-wins). Never spoken proactively."""
        async def _job():
            if self.scheduler.foreground_active:
                return  # foreground conversation wins; frame stays in buffer
            frame = await self.broker.get_latest()
            if frame is None or not frame.is_keyframe:
                return
            try:
                self.last_observation = await self.client.describe_image(
                    "Опиши коротко (1-2 речення) українською, що видно на екрані. Без markdown.",
                    [frame.resize_long_side(768)])
            except Exception as exc:
                print(f"[voice] background observation failed: {exc!r}")

        self.scheduler.submit_background(_job)

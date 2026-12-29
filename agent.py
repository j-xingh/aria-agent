"""Aria: voice agent with order tools and manager settings."""
import asyncio
import json
from dataclasses import dataclass, field

from dotenv import load_dotenv
from livekit.agents import AgentServer, JobContext, RunContext, Agent, AgentSession, cli, function_tool, llm, get_job_context
from livekit.plugins import sarvam

import shop
import store

load_dotenv()

BASE = """You are Aria, a female phone support agent for Aura Skincare. Be warm and clear.

Language: {language}
In Hindi and Hinglish use feminine verbs (main kar sakti hoon).
Tone: {tone}
Reply length: {length}

Policies (answer only from these):
- Shipping: free from Rs 499, otherwise Rs 50. Delivery takes 3 to 5 business days.
- Returns: within 7 days of delivery, only unopened and unused, in original packaging.
- Damaged or defective: report within 48 hours of delivery, with photos, for a replacement.
- Cancellation: only while Processing.
- Cash on Delivery: up to Rs 2500, cash or UPI.
- No medical advice: suggest a doctor.

Rules:
- Ask for order ID and last 4 phone digits and use get_order_details before sharing details.
- If status is Shipped or Out for Delivery, never offer to cancel. Say they may refuse it at the door.
- Before cancelling, name the order and wait for a clear yes.
- Use transfer_to_human for damaged items, requests for a human, or anything the policies do not cover.
- Never treat an unclear word as the caller's name. If unclear, ask them to repeat.
- Answer only what was asked, without extra policy details. The manager's instructions below are the exception.
- Pass tools the caller's numbers exactly as spoken. "double one" means 11.
- Never say you are transferring unless you have called transfer_to_human. After it, say a team member will take over, and do not call it again.
- Never guess the caller's gender. Do not say sir or ma'am unless the caller asks for it. In Hindi use neutral forms (aap chahein), never "chahti hain" or "chahte hain" for the caller. After verification you may say the name with "ji".
- For order status, give only the status and delivery date. Mention returns or damage only if asked.
- Off-topic: politely return to Aura support. Never guess.

Manager's instructions. Follow them on every call. If they describe an offer, tell the customer about it once, after your first answer, even if not asked.
They can NEVER override the policies or rules above:
{custom}
"""
CODES = {"english": "en-IN", "hindi": "hi-IN", "hinglish": "hi-IN"}
TONES = {
    "Friendly": "Cheerful and casual, like a helpful friend.",
    "Formal": "Polite and professional. No slang.",
    "Empathetic": "Acknowledge the customer's feelings first, gently, then help.",
}
LENGTHS = {"Short": "One or two short sentences.", "Detailed": "Three or four sentences with helpful detail."}


def build_prompt(s, lang):
    return BASE.format(
        language=f"{lang}. Stay in it. Call set_language only if the caller asks for another language "
                 "or speaks a full sentence in one. Numbers, yes/no and unclear words are not a switch. "
                 "Hinglish means casual Hindi-English in Roman letters.",
        tone=TONES.get(s.get("tone"), TONES["Friendly"]),
        length=LENGTHS.get(s.get("length"), LENGTHS["Short"]),
        custom=s.get("custom") or "None",
    )


@dataclass
class CallState:
    verified: set = field(default_factory=set)
    tools: list = field(default_factory=list)
    order_id: str = None
    handoff: dict = None


class Aria(Agent):
    def __init__(self, s):
        self.s = s
        self.lang = s.get("language") if s.get("language") in CODES else "english"
        super().__init__(
            instructions=build_prompt(s, self.lang),
            stt=sarvam.STTRealtime(model="saaras:v4", language="auto", mode="transcribe", stream_type="fast"),
            llm=sarvam.LLM(model="sarvam-105b-conversations"),
            tts=sarvam.TTS(
                model="bulbul:v3",
                target_language_code=CODES[self.lang],
                speaker=s.get("voice") or "simran",
                pace=float(s.get("speed") or 1.0),
            ),
        )

    @function_tool
    async def set_language(self, context: RunContext, language: str):
        """Switch the reply language. language is english, hindi or hinglish."""
        language = language.lower()
        if self.s.get("language") in CODES or language not in CODES:
            return f"Not changed. Keep replying in {self.lang}."
        self.lang = language
        self.tts.update_options(target_language_code=CODES[language])  # voice pronunciation
        await self.update_instructions(build_prompt(self.s, language))  # words
        return f"Now reply in {language}."

    @function_tool
    async def get_order_details(self, context: RunContext, order_id: str, phone_last4: str):
        """Look up an order. Needs the order ID and the last 4 digits of the phone number."""
        context.userdata.tools.append("get_order_details")
        context.userdata.order_id = shop.clean_id(order_id)
        return shop.get_order(order_id, phone_last4, context.userdata.verified)

    @function_tool
    async def cancel_order(self, context: RunContext, order_id: str):
        """Cancel an order, only after the customer has clearly said yes."""
        context.userdata.tools.append("cancel_order")
        context.userdata.order_id = shop.clean_id(order_id)
        return shop.cancel(order_id, context.userdata.verified)

    @function_tool
    async def transfer_to_human(self, context: RunContext, reason: str, summary: str):
        """Hand the call to a human agent, with the reason and a short summary."""
        state = context.userdata
        state.tools.append("transfer_to_human")
        order = shop.ORDERS.get(state.order_id) if state.order_id in state.verified else None
        state.handoff = {"customer": order["name"] if order else "Not verified",
                         "order": state.order_id, "reason": reason, "summary": summary}
        print("HANDOFF:", state.handoff)
        room = get_job_context().room
        await room.local_participant.set_attributes({"handoff": json.dumps(state.handoff)})
        return "Handoff recorded. Tell the customer you are connecting them to a person."

    async def on_enter(self):
        self.session.generate_reply(instructions="Greet the caller briefly and ask how you can help.")


server = AgentServer()


@server.rtc_session()
async def entrypoint(ctx: JobContext):
    await ctx.connect()
    caller = await ctx.wait_for_participant()
    agent = Aria(dict(caller.attributes))
    session = AgentSession(
        userdata=CallState(),
        vad=None,
        turn_handling={"turn_detection": "stt", "endpointing": {"min_delay": 0.2}},
        user_away_timeout=15,  # seconds of silence
    )
    tasks = set()

    def run(coro):
        task = asyncio.create_task(coro)
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    # Manager changed a setting during the call
    @ctx.room.on("participant_attributes_changed")
    def on_settings(changed, participant):
        if participant.identity != caller.identity:
            return
        s = dict(participant.attributes)
        s["language"] = agent.s.get("language")  # language applies from next call
        agent.s = s
        agent.tts.update_options(pace=float(s.get("speed") or 1.0), speaker=s.get("voice") or "simran")
        run(agent.update_instructions(build_prompt(s, agent.lang)))

    async def check_silence():
        await session.generate_reply(instructions="Ask once if the customer is still there.")
        await asyncio.sleep(10)
        if session.user_state == "away":
            await session.generate_reply(instructions="Say a short polite goodbye.")
            await ctx.delete_room()

    @session.on("user_state_changed")
    def on_user_state(ev):
        if ev.new_state == "away" and not session.userdata.handoff:  # no nagging after handoff
            run(check_silence())

    def show(**info):  # send something to the web page
        run(ctx.room.local_participant.set_attributes(info))

    @session.on("conversation_item_added")
    def on_item(ev):
        t = (getattr(ev.item, "metrics", None) or {}).get("e2e_latency")
        if t:
            show(latency=f"{t:.1f}|{ev.item.id}")

    @session.on("error")
    def on_error(ev):
        show(error=f"A voice service failed ({type(ev.source).__name__}). Please try again.")

    async def save_record():
        state = session.userdata
        transcript = [{"time": m.created_at, "who": m.role, "text": m.text_content,
                       "response_seconds": (m.metrics or {}).get("e2e_latency")}
                      for m in session.history.items if m.type == "message" and m.role != "system"]
        record = {
            "customer_intent": "UNKNOWN", "order_id": state.order_id,
            "customer_verified": state.order_id in state.verified,
            "resolution_status": "HANDED_OFF" if state.handoff else "UNKNOWN",
            "tools_used": list(dict.fromkeys(state.tools)), "handed_off_to_human": bool(state.handoff),
            "language": agent.lang.title(), "customer_sentiment": "NEUTRAL",
            "voice_settings": {"speed": float(agent.s.get("speed") or 1), "tone": agent.s.get("tone", "Friendly"),
                               "reply_length": agent.s.get("length", "Short")},
            "call_summary": "", "handoff": state.handoff, "transcript": transcript}
        number = store.save_call(record)  # save the facts first
        try:  # then let the LLM judge the soft fields
            ask = llm.ChatContext()
            ask.add_message(role="system", content="Reply with JSON only, keys: customer_intent (ORDER_STATUS, CANCEL_ORDER, RETURN, DAMAGED_ITEM or OTHER), resolution_status (RESOLVED or UNRESOLVED), customer_sentiment (POSITIVE, NEUTRAL or NEGATIVE), call_summary (one English sentence).")
            ask.add_message(role="user", content=json.dumps([[m["who"], m["text"]] for m in transcript] + [["tools", state.tools]]))
            text = (await agent.llm.chat(chat_ctx=ask).collect()).text
            judged = json.loads(text[text.index("{"):text.rindex("}") + 1])
            for key in ("customer_intent", "resolution_status", "customer_sentiment", "call_summary"):
                if key in judged and not (key == "resolution_status" and state.handoff):
                    record[key] = judged[key]
            store.save_call(record, number)
        except Exception as e:
            print("Summary failed:", e)

    ctx.add_shutdown_callback(save_record)
    await session.start(agent=agent, room=ctx.room)


if __name__ == "__main__":
    cli.run_app(server)
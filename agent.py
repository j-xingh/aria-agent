"""Step 2: Aria can look up, cancel and hand off orders."""
from dataclasses import dataclass, field

from dotenv import load_dotenv
from livekit.agents import AgentServer, JobContext, RunContext, cli, function_tool
from livekit.agents.voice import Agent, AgentSession
from livekit.plugins import sarvam

import shop

load_dotenv()  # reads the keys from the .env file

# Aria's personality. This is the "system prompt".
INSTRUCTIONS = """
You are Aria, a phone support agent for Aura Skincare.
Be warm, clear and brief: one or two short sentences per reply.
Reply in the language the customer uses: English, Hindi or Hinglish.

Policies (answer only from these):
- Shipping: free from Rs 499, otherwise Rs 50. Delivery takes 3 to 5 business days.
- Returns: within 7 days of delivery, only unopened and unused, in original packaging.
- Damaged or defective: report within 48 hours of delivery, with photos, for a replacement.
- Cancellation: only while Processing. If Shipped or Out for Delivery, the customer may refuse it at the door.
- Cash on Delivery: orders up to Rs 2500, pay by cash or UPI.
- No offers or discounts. No medical advice: suggest a doctor.

Rules:
- Before sharing order details, ask for the order ID and last 4 phone digits, then use get_order_details.
- Before cancelling, say which order and wait for a clear yes.
- Use transfer_to_human for damaged products, requests for a human, or questions the policies do not cover.
- For off-topic questions, politely return to Aura support. Never guess.
"""


class Aria(Agent):
    def __init__(self):
        super().__init__(
            instructions=INSTRUCTIONS,
            # Ears: speech to text
            stt=sarvam.STTRealtime(
                model="saaras:v4",
                language="auto",
                mode="transcribe",
                stream_type="fast",
            ),
            # Brain: the LLM
            llm=sarvam.LLM(model="sarvam-105b-conversations"),
            # Mouth: text to speech (Indian English voice for now)
            tts=sarvam.TTS(
                model="bulbul:v4-flash",
                target_language_code="en-IN",
                speaker="simran_en_customer",
            ),
        )

    # Tools: the LLM asks, our Python code decides.
    # The text in triple quotes tells the LLM when to use each one.
    @function_tool
    async def get_order_details(self, context: RunContext, order_id: str, phone_last4: str):
        """Look up an order. Needs the order ID and the last 4 digits of the phone number."""
        return shop.get_order(order_id, phone_last4, context.userdata.verified)

    @function_tool
    async def cancel_order(self, context: RunContext, order_id: str):
        """Cancel an order, only after the customer has clearly said yes."""
        return shop.cancel(order_id, context.userdata.verified)

    @function_tool
    async def transfer_to_human(self, context: RunContext, reason: str, summary: str):
        """Hand the call to a human agent, with the reason and a short summary."""
        print("HANDOFF:", reason, "|", summary)
        return "Handoff recorded. Tell the customer you are connecting them to a person."

    async def on_enter(self):
        # Aria speaks first, like a real support call
        self.session.generate_reply(instructions="Greet the caller and ask how you can help.")


@dataclass
class CallState:
    """What we remember during one call."""
    verified: set = field(default_factory=set)


server = AgentServer()


@server.rtc_session()  # runs each time a call starts
async def entrypoint(ctx: JobContext):
    session = AgentSession(
        userdata=CallState(),  # a fresh memory for every call
        vad=None,  # Sarvam detects when you start and stop speaking
        turn_handling={
            "turn_detection": "stt",
            "endpointing": {"min_delay": 0.2},
        },
    )
    await session.start(agent=Aria(), room=ctx.room)


if __name__ == "__main__":
    cli.run_app(server)
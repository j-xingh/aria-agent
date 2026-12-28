"""Step 1: Aria can hear you and talk back. No tools or orders yet."""
from dotenv import load_dotenv
from livekit.agents import AgentServer, JobContext, cli
from livekit.agents.voice import Agent, AgentSession
from livekit.plugins import sarvam

load_dotenv()  # reads the keys from the .env file

# Aria's personality. This is the "system prompt".
INSTRUCTIONS = """
You are Aria, a phone support agent for Aura Skincare.
Be warm, clear and brief: one or two short sentences per reply.
Reply in the language the customer uses: English, Hindi or Hinglish.
You cannot look up orders yet. Never make up order or policy details.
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

    async def on_enter(self):
        # Aria speaks first, like a real support call
        self.session.generate_reply(instructions="Greet the caller and ask how you can help.")


server = AgentServer()


@server.rtc_session()  # runs each time a call starts
async def entrypoint(ctx: JobContext):
    session = AgentSession(
        vad=None,  # Sarvam detects when you start and stop speaking
        turn_handling={
            "turn_detection": "stt",
            "endpointing": {"min_delay": 0.2},
        },
    )
    await session.start(agent=Aria(), room=ctx.room)


if __name__ == "__main__":
    cli.run_app(server)
import os
from twilio.rest import Client
from dotenv import load_dotenv

load_dotenv()


def send_whatsapp_message(to_phone: str, body: str):
    client = Client(os.getenv("TWILIO_ACCOUNT_SID"), os.getenv("TWILIO_AUTH_TOKEN"))
    client.messages.create(
        from_=f"whatsapp:{os.getenv('TWILIO_WHATSAPP_NUMBER')}",
        to=f"whatsapp:{to_phone}",
        body=body,
    )

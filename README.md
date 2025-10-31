# WhatsApp Web Message Sender (Python + Selenium)

Automate sending personalized WhatsApp messages to multiple contacts using WhatsApp Web — no API key or business account required.

This script uses Selenium WebDriver to open WhatsApp Web in your browser, load your contact list, and send prewritten messages automatically while keeping your login session safe through a persistent Chrome or Edge profile.

---

## Features

- Send the same message to multiple contacts automatically  
- Uses official WhatsApp Web (safe if used responsibly)  
- Automatically formats numbers (adds country code, skips invalid ones)  
- Saves login session (scan QR only once)  
- Configurable sleep delay and random jitter to control speed  
- Retry logic for network or UI delays  
- Works with Chrome or Edge

---

## Dependencies

Install Python 3.8 or higher, then install the required packages:

```bash
pip install selenium webdriver-manager

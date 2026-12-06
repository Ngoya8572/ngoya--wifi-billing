NGOYA WiFi Billing System - Option A starter

REQUIREMENTS
- Kali Linux
- Python 3
- A phone with mobile data and hotspot
- Laptop connected to the phone hotspot

INSTALL
1. Extract the ZIP.
2. Open a terminal in the NGOYA-WIFI folder.
3. Run:
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt

START
   python app.py

Open on the laptop:
   http://127.0.0.1:5000

Open from a customer device connected to the same phone hotspot:
   http://LAPTOP_IP:5000

To find the laptop IP:
   hostname -I

DEFAULT ADMIN LOGIN
   Username: admin
   Password: ChangeMe123!

SECURITY
- Change the default admin password before real use.
- Do not expose this development app to the public internet.
- Use a strong FLASK_SECRET_KEY before deployment.
- This is a local prototype; it does not implement automatic captive portal redirection,
  per-device access control, bandwidth limits, or M-Pesa Daraja verification.
- Voucher activation only records a start time. You must manage hotspot access manually.
- Check your mobile operator's terms and data-plan rules before reselling connectivity.

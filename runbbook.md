.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt

PS C:\Users\P Santikary\Documents\Helixvm - black - laptop\engineeringpulse\apps\api> uvicorn app.main:app --reload --port 8000


PS C:\Users\P Santikary\Documents\Helixvm - black - laptop\engineeringpulse\apps\web> npm ci 

PS C:\Users\P Santikary\Documents\Helixvm - black - laptop\engineeringpulse\apps\web> npm run dev




deactivate
Remove-Item -Recurse -Force .venv
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
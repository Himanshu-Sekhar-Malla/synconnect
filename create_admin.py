import os
from dotenv import load_dotenv
from supabase import create_client, Client
from werkzeug.security import generate_password_hash

# Load environment variables
load_dotenv()

# Initialize Supabase client
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

def create_admin():
    email = "admin@synconnect.com"
    password = "adminpassword123"
    
    # Check if admin already exists
    existing = supabase.table("users").select("id").eq("email", email).execute()
    if existing.data:
        print("Admin user already exists!")
        return

    # Hash the password because the login system checks with check_password_hash
    hashed_password = generate_password_hash(password)

    # Insert admin into the database
    response = supabase.table("users").insert({
        "name": "Super Admin",
        "email": email,
        "password": hashed_password,
        "role": "admin",
        "status": "approved"
    }).execute()

    print("Success! Admin user created.")
    print(f"Login Email: {email}")
    print(f"Login Password: {password}")

if __name__ == "__main__":
    create_admin()

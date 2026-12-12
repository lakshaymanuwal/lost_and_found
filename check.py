import os, requests
for line in open(".env"):
    if "=" in line and not line.startswith("#"):
        k, v = line.strip().split("=", 1)
        os.environ[k] = v
url, key = os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"]
print("URL:", url)
print("Key starts with:", key[:12], "| length:", len(key))
r = requests.get(f"{url}/rest/v1/items?select=id&limit=1",
                 headers={"apikey": key, "Authorization": f"Bearer {key}"})
print(r.status_code, r.text[:300])
# -*- coding: utf-8 -*-
import time
import socket
import urllib.request
import json

with open("token.txt", "r") as f:
    token = f.read().strip()

print("1. DNS TEST")
t = time.time()

try:
    addresses = socket.getaddrinfo("tapi.bale.ai", 443)
    print("DNS time: {:.3f} sec".format(time.time() - t))
    print("Addresses:", addresses)
except Exception as e:
    print("DNS ERROR:", e)

print("\n2. PROXY TEST")
proxies = urllib.request.getproxies()
print("Proxy configured:", bool(proxies))
print("Proxy types:", list(proxies.keys()))

print("\n3. HTTPS TEST")
url = "https://tapi.bale.ai/bot" + token + "/getMe"
t = time.time()

try:
    response = urllib.request.urlopen(url, timeout=20)
    result = json.loads(response.read().decode("utf-8"))
    print("HTTPS time: {:.3f} sec".format(time.time() - t))
    print("API OK:", result.get("ok"))
except Exception as e:
    print("HTTPS ERROR:", e)
    print("Elapsed: {:.3f} sec".format(time.time() - t))
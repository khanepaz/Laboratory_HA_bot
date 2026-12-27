# -*- coding: utf-8 -*-
import json
import time
import urllib.request

with open("token.txt", "r") as f:
    token = f.read().strip()

url = "https://tapi.bale.ai/bot" + token + "/getMe"

for i in range(1, 6):
    start = time.time()

    try:
        req = urllib.request.Request(url)
        response = urllib.request.urlopen(req, timeout=20)
        result = json.loads(response.read().decode("utf-8"))

        elapsed = time.time() - start

        print("Test {}: {:.3f} sec | OK: {}".format(
            i, elapsed, result.get("ok")))

    except Exception as e:
        print("Test {}: ERROR: {}".format(i, str(e)))

    time.sleep(2)
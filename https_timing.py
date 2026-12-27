# -*- coding: utf-8 -*-
import time
import http.client

with open("token.txt", "r") as f:
    token = f.read().strip()

host = "tapi.bale.ai"
path = "/bot" + token + "/getMe"

conn = http.client.HTTPSConnection(host, timeout=20)

try:
    # اتصال TCP و برقراری TLS
    start = time.time()
    conn.connect()
    print("TCP + TLS: {:.3f} sec".format(time.time() - start))

    # سه درخواست روی همان اتصال
    for i in range(1, 4):
        start = time.time()

        conn.request("GET", path)
        response = conn.getresponse()
        body = response.read()

        elapsed = time.time() - start

        print("Request {}: {:.3f} sec | HTTP: {} | Bytes: {}".format(
            i, elapsed, response.status, len(body)))

finally:
    conn.close()
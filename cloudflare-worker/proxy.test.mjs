import assert from "node:assert/strict";
import { afterEach, test } from "node:test";

import worker from "./proxy.js";

const env = { PROXY_KEY: "k-123" };
const realFetch = globalThis.fetch;
let forwarded;

globalThis.fetch = async (url, init) => {
    forwarded = { url, init };
    return new Response("{}", { status: 200, headers: { "Set-Cookie": "a=1" } });
};

afterEach(() => { forwarded = undefined; });
process.on("exit", () => { globalThis.fetch = realFetch; });

function call(path, headers = {}) {
    return worker.fetch(new Request("https://w.example" + path, {
        method: "POST", headers, body: "{}",
    }), env);
}

test("a wrong or missing key is refused with the body the bot recognises", async () => {
    for (const headers of [{}, { "X-Proxy-Key": "nope" }]) {
        const res = await call("/_api/graphql", headers);
        assert.equal(res.status, 403);
        assert.equal(await res.text(), "proxy key refused");
    }
    assert.equal(forwarded, undefined);
});

test("no key configured refuses everything", async () => {
    const res = await worker.fetch(new Request("https://w.example/_api/graphql",
        { method: "POST", headers: { "X-Proxy-Key": "" } }), {});
    assert.equal(res.status, 403);
});

test("the bot's paths go to stake.com without the key or CF headers", async () => {
    for (const path of ["/_api/graphql", "/_api/casino/limbo/bet", "/_api/casino/dice/roll"]) {
        const res = await call(path, { "X-Proxy-Key": "k-123", "CF-Connecting-IP": "1.2.3.4",
                                       "x-access-token": "tok" });
        assert.equal(res.status, 200);
        assert.equal(res.headers.get("Set-Cookie"), "a=1");
        assert.equal(forwarded.url, "https://stake.com" + path);
        assert.equal(forwarded.init.headers.get("X-Proxy-Key"), null);
        assert.equal(forwarded.init.headers.get("CF-Connecting-IP"), null);
        assert.equal(forwarded.init.headers.get("x-access-token"), "tok");
    }
});

test("any other path is 404 and never forwarded", async () => {
    for (const path of ["/", "/_api/user", "/_api/casino/mines/bet", "/bet/_api/graphql"]) {
        const res = await call(path, { "X-Proxy-Key": "k-123" });
        assert.equal(res.status, 404);
    }
    assert.equal(forwarded, undefined);
});

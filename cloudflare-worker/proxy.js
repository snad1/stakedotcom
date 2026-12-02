// stake-proxy Worker: forwards the bot's Stake API calls from your Worker URL to stake.com.
//
// Why this works:
//   Cloudflare Workers run on CF's own network. fetch() from a Worker to a
//   CF-protected site (like stake.com) bypasses the IP-based bot scoring that
//   blocks datacenter IPs. The bot points at your Worker URL instead of stake.com.
//
// Cost: free tier = 100,000 requests/day, more than enough for any betting bot.
//
// Deployment (5 minutes):
//   1. Sign up free at https://dash.cloudflare.com/sign-up
//   2. Go to Workers & Pages -> Create -> Hello World template -> Deploy
//   3. Edit the worker code: paste the contents of THIS file, then Deploy
//   4. Settings -> Variables and Secrets -> add a Secret named PROXY_KEY with a long
//      random value. Without it the Worker refuses every request.
//   5. On the bot's host set the same value as STAKE_PROXY_KEY, and point the bot at
//      the Worker:  stake.py --api-base https://<name>.<account>.workers.dev
//
// Security: only requests carrying X-Proxy-Key equal to PROXY_KEY are forwarded, and
// only to the three paths the bot uses; anything else gets 404. The bot's access
// tokens pass through unchanged and are never stored here.

const ALLOWED_PATHS = new Set([
    "/_api/graphql",
    "/_api/casino/limbo/bet",
    "/_api/casino/dice/roll",
]);

const STRIPPED_HEADERS = [
    "Host", "CF-Connecting-IP", "CF-IPCountry", "CF-Ray", "CF-Visitor",
    "X-Forwarded-For", "X-Forwarded-Proto", "X-Proxy-Key",
];

export default {
    async fetch(request, env) {
        const expected = env.PROXY_KEY;
        if (!expected || request.headers.get("X-Proxy-Key") !== expected) {
            return new Response("proxy key refused", { status: 403 });
        }
        const url = new URL(request.url);
        if (!ALLOWED_PATHS.has(url.pathname)) {
            return new Response("Not found", { status: 404 });
        }

        const headers = new Headers(request.headers);
        for (const name of STRIPPED_HEADERS) {
            headers.delete(name);
        }

        return fetch("https://stake.com" + url.pathname + url.search, {
            method: request.method,
            headers,
            body: ["GET", "HEAD"].includes(request.method) ? undefined : request.body,
            redirect: "manual",
        });
    },
};

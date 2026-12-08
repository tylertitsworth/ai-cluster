import { readFileSync } from "node:fs";

const native = globalThis.fetch;
const foundry = () => process.env.FOUNDRY_URL || "";

if ( !process.env.FOUNDRY_PASSWORD ) console.warn("FOUNDRY_PASSWORD is empty: every join will fail. Set the foundry Secret's playerPassword key.");

const playerPasswords = () => {
  try {
    return JSON.parse(readFileSync(process.env.PLAYER_PASSWORDS_FILE || "/players/playerPasswords.json", "utf8")) || {};
  } catch {
    return {};
  }
};

const names = new Map();

const cacheNames = text => {
  for ( const frame of text.split("\x1e") ) {
    if ( !/^43/.test(frame) ) continue;
    try {
      const ack = JSON.parse(frame.slice(3));
      const data = Array.isArray(ack) ? ack[0] : ack;
      for ( const u of data?.users || [] ) names.set(u._id, u.name);
    } catch {}
  }
};

const cookieOf = headers => {
  if ( !headers ) return "";
  if ( typeof headers.get === "function" ) return headers.get("cookie") || "";
  return headers.cookie || "";
};

const locationIs = (res, path) => (res.headers.get("location") || "").split("?")[0].endsWith(path);

const redirect = to => new Response(null, { status: 302, headers: { location: to } });

const worldRunning = async () => {
  try {
    return !!(await (await native(`${foundry()}/api/status`)).json()).active;
  } catch {
    return false;
  }
};

const translate = async (input, init) => {
  const url = typeof input === "string" ? input : input?.url || "";

  if ( url.includes("/socket.io/") && !url.includes("session=") ) {
    const m = /(?:^|;\s*)session=([^;]+)/.exec(cookieOf(init.headers));
    if ( m ) {
      const u = new URL(url);
      u.searchParams.set("session", m[1]);
      input = u.toString();
    }
  }

  if ( typeof init.body === "string" && init.body.includes('"action":"join"') ) {
    const body = JSON.parse(init.body);
    if ( body.userId && !body.userid ) {
      body.userid = body.userId;
      delete body.userId;
    }
    const passwords = playerPasswords();
    const password = passwords[names.get(body.userid)] ?? passwords[body.userid];
    if ( password ) body.password = password;
    init = { ...init, body: JSON.stringify(body) };
  }

  if ( init.method === "POST" && url.endsWith("/auth") ) {
    const res = await native(input, init);
    if ( res.status >= 300 && res.status < 400 && locationIs(res, "/auth") && await worldRunning() ) {
      return redirect(`${new URL(url).origin}/setup`);
    }
    return res;
  }

  if ( init.method === "POST" && url.endsWith("/setup") && typeof init.body === "string" && init.body.includes('"action":"worldShutdown"') ) {
    const { adminPassword } = JSON.parse(init.body);
    const res = await native(`${foundry()}/join`, { ...init, body: JSON.stringify({ action: "shutdown", adminPassword }) });
    const data = await res.clone().json().catch(() => null);
    return data?.status === "success" ? redirect(`${new URL(url).origin}/setup`) : res;
  }

  const res = await native(input, init);
  if ( url.includes("/socket.io/") ) cacheNames(await res.clone().text());
  return res;
};

globalThis.fetch = (input, init = {}) => translate(input, init);

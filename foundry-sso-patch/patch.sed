s|^import { PORT, MCP_PORT, MCP_TOKEN, PROXY_SECRET, FOUNDRY, SIGN_OUT, PASSWORD, TABLE_USER, isAdmin, log } from "./config.js";|import { PORT, MCP_PORT, MCP_TOKEN, PROXY_SECRET, FOUNDRY, SIGN_OUT, PASSWORD, TABLE_USER, USER_MAP, inWorld, isAdmin, log } from "./config.js";|
s@^const joinable = .*@const joinable = (users, ak, world) => { const names = inWorld(USER_MAP, world).filter(e => e.username === String(ak.username).toLowerCase()).map(e => String(e.name).toLowerCase()); return (users || []).filter(u => names.includes(String(u.name).toLowerCase())); };@
/searchParams\.set("phone"/d

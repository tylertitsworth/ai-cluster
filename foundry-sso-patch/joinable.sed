s|^const joinable = .*|const joinable = (users, ak, world) => { const me = playerOf(users, ak, world); return me ? [me] : []; };|

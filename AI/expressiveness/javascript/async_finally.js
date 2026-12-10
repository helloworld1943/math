"use strict";
const events = [];
async function work() {
  try { events.push("before"); await Promise.resolve(); events.push("after"); }
  finally { events.push("finally"); }
}
const done = work();
events.push("sync");
queueMicrotask(() => events.push("tick"));
done.then(() => console.log(JSON.stringify({ events })));

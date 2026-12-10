"use strict";
const events = [];
let receiverIsObj = false;
let actualArgument;
const proto = {
  method(value) { events.push("method"); receiverIsObj = this === obj; actualArgument = value; },
};
const obj = Object.create(proto);
Object.defineProperty(obj, "input", { get() { events.push("getter"); return 7; } });
obj.method(obj.input);
console.log(JSON.stringify({ events, receiverIsObj, actualArgument, inherited: !Object.hasOwn(obj, "method") }));

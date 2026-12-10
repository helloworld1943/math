"use strict";
const a = {};
const b = {};
a.next = b;
b.next = a;
a.self = a;
console.log(JSON.stringify({ roundTrip: a.next.next === a, self: a.self === a, distinct: a !== b }));

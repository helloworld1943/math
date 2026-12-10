"use strict";
let count = 0;
const next = () => ++count;
const first = next();
const second = next();
console.log(JSON.stringify({ values: [first, second], count }));

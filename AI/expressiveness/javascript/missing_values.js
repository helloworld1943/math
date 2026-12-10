"use strict";
const object = { present: undefined, nullable: null };
console.log(JSON.stringify({
  missingOwn: Object.hasOwn(object, "missing"),
  undefinedOwn: Object.hasOwn(object, "present"),
  equalReads: object.missing === object.present,
  nullIsUndefined: object.nullable === undefined,
}));

// Names are stored "Last, First Middle". This puts the given name back in front, for greetings and initials.
export const inOrder = (name) => name.split(",").reverse().join(" ").trim();

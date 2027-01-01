// What the browser remembers. Keys: this tab only. Choices and talks: this browser only.
const KEYS = "keys", CHOICES = "choices";
const read = (area, name) => { try { return JSON.parse(area.getItem(name)) ?? {}; } catch { return {}; } };

export const keys = {
  get: (provider) => read(sessionStorage, KEYS)[provider] ?? "",
  set: (provider, key) => sessionStorage.setItem(KEYS, JSON.stringify({ ...read(sessionStorage, KEYS), [provider]: key })),
};
export const choices = {
  get: () => read(localStorage, CHOICES),
  set: (value) => localStorage.setItem(CHOICES, JSON.stringify({ ...read(localStorage, CHOICES), ...value })),
};

let opening;
function database() {
  return (opening ??= new Promise((resolve, reject) => {
    const request = indexedDB.open("companion", 1);
    request.onupgradeneeded = () => request.result.createObjectStore("talks", { keyPath: "id" }).createIndex("updated", "updated");
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  }));
}
async function run(mode, action) {
  const store = (await database()).transaction("talks", mode).objectStore("talks");
  return new Promise((resolve, reject) => {
    const request = action(store);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}
export const talks = {
  save: (talk) => run("readwrite", (s) => s.put(talk)),
  all: async () => (await run("readonly", (s) => s.index("updated").getAll())).reverse(),
  remove: (id) => run("readwrite", (s) => s.delete(id)),
  clear: () => run("readwrite", (s) => s.clear()),
};

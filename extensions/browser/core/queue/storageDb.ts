/** Dedicated IndexedDB handle. The caller owns its lifecycle. */
export function openQueue(factory: IDBFactory, name: string): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = factory.open(name, 1);
    let blocked = false;
    request.onupgradeneeded = () => {
      const store = request.result.createObjectStore("items", { keyPath: "id" });
      store.createIndex("created", "created");
      request.result.createObjectStore("meta");
    };
    request.onerror = () => reject(new Error("Queue unavailable"));
    request.onblocked = () => { blocked = true; reject(new Error("Queue unavailable")); };
    request.onsuccess = () => {
      if (blocked) { request.result.close(); return; }
      request.result.onversionchange = () => request.result.close();
      resolve(request.result);
    };
  });
}

export function requestResult<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(new Error("Queue request failed"));
  });
}

export function transactionDone(transaction: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    transaction.oncomplete = () => resolve();
    transaction.onabort = () => reject(new Error("Queue transaction aborted"));
    transaction.onerror = () => {}; // Abort is the terminal outcome.
  });
}

export function visit(store: IDBObjectStore, action: (cursor: IDBCursorWithValue) => void): Promise<void> {
  return new Promise((resolve, reject) => {
    const request = store.index("created").openCursor();
    request.onerror = () => reject(new Error("Queue cursor failed"));
    request.onsuccess = () => {
      const cursor = request.result;
      if (!cursor) return resolve();
      try { action(cursor); cursor.continue(); }
      catch { reject(new Error("Queue cursor failed")); }
    };
  });
}

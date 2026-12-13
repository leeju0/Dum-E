export type QueuedTurn = { id: string; text: string; webSearch: boolean };

const key = (chatId: string | null) => "dume.queue." + (chatId ?? "new");

export function readQueue(chatId: string | null): QueuedTurn[] {
  try {
    const data = JSON.parse(localStorage.getItem(key(chatId)) ?? "[]");
    if (!Array.isArray(data)) return [];
    return data.filter(item => typeof item?.id === "string" && typeof item.text === "string"
      && item.text.trim() && typeof item.webSearch === "boolean");
  } catch {
    return [];
  }
}

export function saveQueue(chatId: string | null, items: QueuedTurn[]) {
  try {
    if (items.length) localStorage.setItem(key(chatId), JSON.stringify(items));
    else localStorage.removeItem(key(chatId));
  } catch {
    // Keep the in-memory queue usable when local storage is unavailable.
  }
}

export type Settings = {
  assistantName: string;
  chatModelPath: string;
  embeddingModelPath: string;
  speechModelPath: string;
};

export const modelKinds = ["chat", "embedding", "speech"] as const;
export type ModelKind = typeof modelKinds[number];

export const modelPathKey = {
  chat: "chatModelPath",
  embedding: "embeddingModelPath",
  speech: "speechModelPath",
} as const;

const storageKey = "dum-e.settings";
const modelsDirectory = "~/Library/Application Support/DUM-E/models";

export const defaultSettings: Settings = {
  assistantName: "DUM-E",
  chatModelPath: `${modelsDirectory}/Gemma-4-E2B-it-4bit`,
  embeddingModelPath: `${modelsDirectory}/multilingual-e5-small`,
  speechModelPath: `${modelsDirectory}/whisper-large-v3-turbo-4bit`,
};

export function readSettings(storage: Pick<Storage, "getItem">): Settings {
  try {
    const saved = JSON.parse(storage.getItem(storageKey) ?? "{}") as Partial<Settings> | null;
    return {
      assistantName: (typeof saved?.assistantName === "string" && saved.assistantName.trim()) || defaultSettings.assistantName,
      chatModelPath: typeof saved?.chatModelPath === "string" ? saved.chatModelPath : defaultSettings.chatModelPath,
      speechModelPath: typeof saved?.speechModelPath === "string" ? saved.speechModelPath : defaultSettings.speechModelPath,
      embeddingModelPath: typeof saved?.embeddingModelPath === "string" ? saved.embeddingModelPath : defaultSettings.embeddingModelPath,
    };
  } catch {
    return { ...defaultSettings };
  }
}

export function saveSettings(storage: Pick<Storage, "setItem">, settings: Settings): Settings {
  const saved = {
    assistantName: settings.assistantName.trim() || defaultSettings.assistantName,
    chatModelPath: settings.chatModelPath.trim(),
    embeddingModelPath: settings.embeddingModelPath.trim(),
    speechModelPath: settings.speechModelPath.trim(),
  };
  storage.setItem(storageKey, JSON.stringify(saved));
  return saved;
}

export function saveInstalledModelPath(
  storage: Pick<Storage, "getItem" | "setItem">,
  kind: ModelKind,
  path: string,
): Settings {
  return saveSettings(storage, { ...readSettings(storage), [modelPathKey[kind]]: path });
}

export function canLoadModel(kind: ModelKind, settings: Settings, installed: Pick<Record<ModelKind, boolean>, "speech">) {
  const path = settings[modelPathKey[kind]].trim();
  if (!path) return false;
  if (kind === "speech") return installed[kind] || path !== defaultSettings[modelPathKey[kind]];
  return true;
}

export function pendingModels(settings: Settings, loaded: Record<ModelKind, string | null>, installed: Pick<Record<ModelKind, boolean>, "speech">) {
  return modelKinds.filter(kind => !loaded[kind] && canLoadModel(kind, settings, installed));
}

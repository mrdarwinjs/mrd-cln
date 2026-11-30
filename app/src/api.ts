// Talks to the Python backend through main.rs: requests out, "backend" events in.
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";

export type Handlers = { log?: (line: string) => void; progress?: (data: any) => void };

type Pending = Handlers & { resolve: (value: any) => void; reject: (error: Error) => void };

const pending = new Map<number, Pending>();
let nextId = 1;

export async function connect(): Promise<void> {
  await listen<any>("backend", ({ payload }) => {
    const entry = pending.get(payload.id);
    if (!entry) return;
    if (payload.event === "log") entry.log?.(payload.data);
    else if (payload.event === "progress") entry.progress?.(payload.data);
    else {
      pending.delete(payload.id);
      if (payload.ok) entry.resolve(payload.result);
      else entry.reject(new Error(payload.error));
    }
  });
  await listen("backend-closed", () => {
    for (const entry of pending.values()) entry.reject(new Error("The backend stopped unexpectedly."));
    pending.clear();
  });
}

export function call<T = any>(method: string, params: object = {}, handlers: Handlers = {}): Promise<T> {
  const id = nextId++;
  return new Promise<T>((resolve, reject) => {
    pending.set(id, { ...handlers, resolve, reject });
    invoke("request", { message: { id, method, params } }).catch((error) => {
      pending.delete(id);
      reject(new Error(String(error)));
    });
  });
}

export const relaunchAsAdmin = () => invoke("relaunch_as_admin");

export class ApiError extends Error {
  constructor({ code = "offline", message = "The app can't be reached. Check your internet, then try again." } = {}) {
    super(message);
    this.code = code;
  }
}

async function post(path, key, body, signal) {
  let response;
  try {
    response = await fetch(path, {
      method: "POST", signal,
      headers: { "X-Provider-Key": key, ...(body && { "Content-Type": "application/json" }) },
      body: body && JSON.stringify(body),
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError();
  }
  if (!response.ok) throw new ApiError(await response.json().catch(() => ({})));
  return response;
}

export const listModels = async (provider, key) => (await post(`/api/providers/${provider}/models`, key)).json();

/** Calls back with each event of a streamed reply. Throws if it ends badly. */
export async function streamChat({ key, signal, ...body }, onEvent) {
  const response = await post("/api/chat", key, body, signal);
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "", finished = false;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    const parts = buffer.split("\n\n");
    buffer = parts.pop();
    for (const part of parts) {
      const event = JSON.parse(part.slice(5));
      if (event.type === "error") throw new ApiError(event);
      finished ||= event.type === "done";
      onEvent(event);
    }
  }
  if (!finished) throw new ApiError({ code: "cut", message: "The reply was cut off. Send your message again." });
}

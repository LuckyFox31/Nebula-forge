/** Reads the events of a stream of server-sent events, one at a time; null once it is closed. */
export function events(response: Response) {
  const reader = response.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  return {
    async next(): Promise<{ event: string; data: unknown } | null> {
      for (;;) {
        const end = buffer.indexOf("\n\n");
        if (end >= 0) {
          const block = buffer.slice(0, end);
          buffer = buffer.slice(end + 2);
          const fields = block.split("\n").filter((line) => !line.startsWith(":"));
          // A comment alone keeps the connection alive: no event.
          if (fields.length === 0) continue;
          const event = fields.find((line) => line.startsWith("event: "))?.slice(7) ?? "message";
          const data = fields
            .filter((line) => line.startsWith("data: "))
            .map((line) => line.slice(6))
            .join("\n");
          return { event, data: JSON.parse(data) };
        }
        const timeout = new Promise<never>((_, reject) => setTimeout(() => reject(new Error("no event in 2 s")), 2000));
        const { value, done } = await Promise.race([reader.read(), timeout]);
        if (done) return null;
        buffer += decoder.decode(value, { stream: true });
      }
    },
    close: () => reader.cancel(),
  };
}

// Reads one password line from stdin and prints its scrypt hash (src/server/password.ts).
// Used by scripts/set-web-password.sh inside the web image: the password never appears on a command
// line, in a file, or in the output.
import { hashPassword } from "../src/server/password.ts";

const chunks: Buffer[] = [];
for await (const chunk of process.stdin) chunks.push(chunk as Buffer);
const password = Buffer.concat(chunks).toString("utf8").replace(/\r?\n$/, "");
try {
  process.stdout.write(`${await hashPassword(password)}\n`);
} catch (err) {
  process.stderr.write(`hash-password: ${(err as Error).message}\n`);
  process.exit(1);
}

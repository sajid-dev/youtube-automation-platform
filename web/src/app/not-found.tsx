import Link from "next/link";

export default function NotFound() {
  return (
    <section aria-labelledby="nf-title" className="notice">
      <h1 id="nf-title">Not found</h1>
      <p>There is nothing at this address.</p>
      <p>
        <Link href="/">Back to the overview</Link>
      </p>
    </section>
  );
}

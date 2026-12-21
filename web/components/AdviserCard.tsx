"use client";

import { Button, Card } from "./ui";

const QUESTIONS = [
  "How are you paid: a fixed fee, a share of my assets, or commission from the products you sell me? Please write it down.",
  "What is your SEBI registration number, and until when is it valid?",
  "Why this product for this goal and this timeline? What else did you consider, and why not those?",
  "What is the total yearly cost to me, including the fund's own expense ratio and any exit load?",
  "What happens to this plan if markets fall by a third in the first year? Would I have to sell?",
  "How will gains be taxed for me, and does the old or new tax regime matter here?",
  "How often will you review it, and how do I leave if I am not happy?",
];

/**
 * This tool plans and explains; it cannot give personal advice. Advice in India has to come from a SEBI-registered investment
 * adviser, so this card turns the result into something to take to one: a summary, how to check the adviser, and what to ask.
 */
export default function AdviserCard({ title = "Take this to an adviser", summary }: { title?: string; summary?: string[] }) {
  return (
    <Card title={title} subtitle="This tool shows trade-offs; it cannot tell you what to buy. For advice about your own money, talk to a registered adviser, and use this to start the conversation."
      action={<Button variant="secondary" className="print:hidden" onClick={() => window.print()}>Print / save as PDF</Button>}>
      {summary && summary.length > 0 && (
        <div className="mb-4 rounded-lg bg-slate-50 p-4">
          <h3 className="text-sm font-semibold text-slate-900">Summary to share</h3>
          <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm text-slate-800">{summary.map((l) => <li key={l}>{l}</li>)}</ul>
          <p className="mt-2 text-xs text-slate-600">Simulations on historical Indian data with simplified assumptions. Not a forecast.</p>
        </div>
      )}
      <div className="grid gap-5 md:grid-cols-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">Check they are allowed to advise</h3>
          <ol className="mt-1 list-decimal space-y-1 pl-5 text-sm text-slate-700">
            <li>Ask for their SEBI registration number. Investment advisers&apos; numbers start with <strong>INA</strong>.</li>
            <li>Search it yourself on{" "}
              <a href="https://www.sebi.gov.in" target="_blank" rel="noopener noreferrer" className="font-medium text-blue-700 underline">sebi.gov.in</a>{" "}
              under the registered intermediaries search (category: Investment Adviser). Do not trust a certificate sent in a chat.</li>
            <li>Match the name, number and validity date. If nothing appears, do not go ahead.</li>
            <li>Be careful with anyone who promises returns, or who is not registered but gives &ldquo;tips&rdquo; on social media.</li>
          </ol>
        </div>
        <div>
          <h3 className="text-sm font-semibold text-slate-900">Questions worth asking</h3>
          <ol className="mt-1 list-decimal space-y-1 pl-5 text-sm text-slate-700">{QUESTIONS.map((q) => <li key={q}>{q}</li>)}</ol>
        </div>
      </div>
    </Card>
  );
}

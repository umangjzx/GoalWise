import Link from "next/link";
import {
  ArrowRightIcon,
  BoltIcon,
  BookOpenIcon,
  CalculatorIcon,
  ScaleIcon,
  InfoIcon,
  SparklesIcon,
  TargetIcon,
} from "@/components/Icons";
import LegacyRedirect from "@/components/LegacyRedirect";

export const metadata = {
  title: "goalwise — see the range of outcomes before you invest or borrow",
  description:
    "Free tools for Indian students and households: what could a SIP become, can I afford this loan, lump sum or monthly, and a multi-goal planner. Built on Indian market and inflation history.",
};

const QUESTIONS = [
  {
    title: "I'm new to investing",
    blurb: "A readiness check, seven steps to start, and the main Indian options with their pros and cons, in plain words.",
    href: "/learn",
    cta: "Start here",
    icon: BookOpenIcon,
    tone: "bg-amber-50 text-amber-700 ring-amber-100",
  },
  {
    title: "If I invest, what could I get?",
    blurb: "Enter a monthly amount and a number of years. See a bad, a typical and a good outcome, and whether your target is likely.",
    href: "/quick",
    cta: "Run a quick check",
    icon: BoltIcon,
    tone: "bg-blue-50 text-blue-700 ring-blue-100",
  },
  {
    title: "Should I take this loan, or invest it all now?",
    blurb: "Stress-test an education loan, see how often paying a loan down beats investing the money, or compare investing a lump sum at once against spreading it out.",
    href: "/decide",
    cta: "Compare the options",
    icon: ScaleIcon,
    tone: "bg-violet-50 text-violet-700 ring-violet-100",
  },
  {
    title: "Quick calculators",
    blurb: "Old or new tax regime, prepay a loan or invest instead, retirement (FIRE), and what inflation does to a goal.",
    href: "/tools",
    cta: "Open the toolkit",
    icon: CalculatorIcon,
    tone: "bg-emerald-50 text-emerald-700 ring-emerald-100",
  },
  {
    title: "I have several goals",
    blurb: "A home, a child's education and retirement share one budget. Set priorities and see which goals are protected if markets fall.",
    href: "/plan",
    cta: "Build a full plan",
    icon: TargetIcon,
    tone: "bg-slate-100 text-slate-700 ring-slate-200",
  },
] as const;

const WHICH = [
  {
    name: "Toolkit calculators",
    href: "/tools",
    use: "You want one number fast, at a return you choose.",
    get: "An instant answer. No simulation, so no range.",
  },
  {
    name: "Quick Check",
    href: "/quick",
    use: "You have one goal and want to know how likely it is.",
    get: "A bad, typical and good outcome from 4,000 simulated futures, in today's money.",
  },
  {
    name: "Decisions",
    href: "/decide",
    use: "You are choosing between two specific things.",
    get: "The answer first, then the odds: a loan's EMI under stress, how often prepaying beats investing, or how often a lump sum beats a SIP.",
  },
  {
    name: "Full plan",
    href: "/plan",
    use: "Several goals compete for the same money.",
    get: "One plan across goals, with priorities, that shows which goals are at risk. Takes longer to fill in.",
  },
] as const;

export default function Landing() {
  return (
    <div className="mx-auto space-y-10">
      <LegacyRedirect />

      <section className="relative overflow-hidden rounded-3xl border border-slate-200/90 bg-gradient-to-br from-slate-900 via-slate-900 to-blue-950 p-6 text-white shadow-sm sm:px-9 sm:py-7 lg:flex lg:items-center lg:justify-between lg:gap-10">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold text-blue-200 ring-1 ring-white/15">
            <SparklesIcon className="size-3.5" />
            Free, no sign-up, built on Indian market history
          </span>
          <h1 className="mt-3 max-w-3xl text-3xl font-bold tracking-tight sm:text-4xl">
            See the range of outcomes before you invest or borrow.
          </h1>
          <p className="mt-2.5 max-w-2xl text-base leading-relaxed text-slate-300">
            Most calculators give one hopeful number. goalwise replays 4,000 possible futures drawn from Indian market and inflation history, so you can see a bad, a
            typical and a good result, all in today&apos;s money.
          </p>
        </div>
        <div className="mt-5 flex flex-wrap gap-3 lg:mt-0 lg:w-72 lg:shrink-0 lg:flex-col">
          <Link
            href="/quick"
            className="inline-flex items-center gap-2 rounded-xl bg-blue-600 px-5 py-3 text-sm font-semibold text-white shadow-xs transition hover:bg-blue-500 lg:justify-center"
          >
            <BoltIcon className="size-4" />
            What could my SIP become?
            <ArrowRightIcon className="size-3.5 opacity-80" />
          </Link>
          <Link
            href="/learn"
            className="inline-flex items-center gap-2 rounded-xl bg-white/10 px-5 py-3 text-sm font-semibold text-white ring-1 ring-white/20 transition hover:bg-white/20 lg:justify-center"
          >
            <BookOpenIcon className="size-4 text-blue-300" />
            I&apos;m new to investing
          </Link>
        </div>
      </section>

      <section aria-labelledby="questions">
        <h2 id="questions" className="text-xl font-bold tracking-tight text-slate-900">
          What do you want to figure out?
        </h2>
        <div className="mt-4 grid gap-3.5 sm:grid-cols-2 lg:grid-cols-6">
          {QUESTIONS.map((q, i) => {
            const Icon = q.icon;
            // five cards: three across the first row, two wider ones below, so no empty corner at any width
            const span = i < 3 ? "lg:col-span-2" : "lg:col-span-3";
            const last = i === QUESTIONS.length - 1 && QUESTIONS.length % 2 === 1 ? "sm:col-span-2" : "";
            return (
              <Link
                key={q.href}
                href={q.href}
                className={`group flex flex-col rounded-2xl border border-slate-200/90 bg-white p-5 ${span} ${last} shadow-[0_1px_2px_rgba(15,23,42,0.03)] transition hover:border-blue-300 hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600`}
              >
                <span className={`flex size-9 items-center justify-center rounded-xl ring-1 ${q.tone}`}>
                  <Icon className="size-5" />
                </span>
                <h3 className="mt-3 text-base font-semibold text-slate-900">{q.title}</h3>
                <p className="mt-1 flex-1 text-sm leading-6 text-slate-600">{q.blurb}</p>
                <span className="mt-3 inline-flex items-center gap-1 text-sm font-semibold text-blue-700 group-hover:text-blue-900">
                  {q.cta}
                  <ArrowRightIcon className="size-3.5 transition group-hover:translate-x-0.5" />
                </span>
              </Link>
            );
          })}
        </div>
      </section>

      <section aria-labelledby="which" className="rounded-2xl border border-slate-200/90 bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
        <h2 id="which" className="text-xl font-bold tracking-tight text-slate-900">
          Not sure which tool to use?
        </h2>
        <p className="mt-1 text-sm text-slate-600">They answer different questions. Start with the simplest one that fits.</p>
        <dl className="mt-4 grid gap-3 sm:grid-cols-2">
          {WHICH.map((w) => (
            <div key={w.name} className="rounded-xl border border-slate-200/80 bg-slate-50/60 p-4">
              <dt className="font-semibold text-slate-900">
                <Link href={w.href} className="underline decoration-slate-300 underline-offset-2 hover:text-blue-800 hover:decoration-blue-400">
                  {w.name}
                </Link>
              </dt>
              <dd className="mt-1 text-sm text-slate-700">
                <span className="font-medium text-slate-900">Use it when: </span>
                {w.use}
              </dd>
              <dd className="mt-0.5 text-sm text-slate-700">
                <span className="font-medium text-slate-900">You get: </span>
                {w.get}
              </dd>
            </div>
          ))}
        </dl>
      </section>

      <section aria-labelledby="read" className="grid gap-5 md:grid-cols-2">
        <div className="rounded-2xl border border-slate-200/90 bg-white p-6">
          <h2 id="read" className="text-lg font-bold tracking-tight text-slate-900">
            How to read a result
          </h2>
          <ul className="mt-3 space-y-2 text-sm leading-6 text-slate-700">
            <li>
              <strong className="text-slate-900">Bad case:</strong> only 1 future in 10 ended up worse than this.
            </li>
            <li>
              <strong className="text-slate-900">Typical case:</strong> half the futures ended up above it, half below.
            </li>
            <li>
              <strong className="text-slate-900">Good case:</strong> only 1 future in 10 ended up better than this.
            </li>
            <li>Amounts are in today&apos;s money, so inflation is already taken out. A past pattern is not a promise.</li>
          </ul>
        </div>
        <div className="rounded-2xl border border-amber-200/80 bg-amber-50/60 p-6">
          <h2 className="flex items-center gap-2 text-lg font-bold tracking-tight text-slate-900">
            <InfoIcon className="size-5 text-amber-700" />
            What this is not
          </h2>
          <ul className="mt-3 space-y-2 text-sm leading-6 text-slate-800">
            <li>It is not investment advice, and it never tells you which fund or product to buy.</li>
            <li>It uses simplified costs and taxes, and the data stops where the history stops.</li>
            <li>
              For advice on your own money, use a SEBI-registered adviser. Each result page shows how to check one.{" "}
              <Link href="/about" className="font-semibold text-amber-900 underline underline-offset-2">
                How it works and its limits
              </Link>
            </li>
          </ul>
        </div>
      </section>
    </div>
  );
}

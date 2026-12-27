import { cookies } from 'next/headers';
import Link from 'next/link';
import React from 'react';
import InterfaceSwitch from '@/components/InterfaceSwitch';
import PixelText from '@/components/office/art/PixelText';
import { Kit, Panel } from '@/components/office/kit';
import { LEGAL_LINKS, type LegalDoc } from '@/lib/legalText';
import { chosen, UI_COOKIE } from '@/lib/ui';

/**
 * The terms, privacy and method pages (#46): one address in both interfaces,
 * with the same text (`lib/legalText.ts`).
 */
export default async function LegalPage({ doc }: { doc: LegalDoc }) {
  const ui = chosen((await cookies()).get(UI_COOKIE)?.value);
  return ui === 'classic' ? <Classic doc={doc} /> : <Office doc={doc} />;
}

function Body({ doc, heading }: { doc: LegalDoc; heading: string }) {
  return (
    <>
      <p className="mb-2">{doc.intro}</p>
      <p className="mb-6 text-sm">Last changed {doc.updated}.</p>
      {doc.sections.map((section) => (
        <section key={section.heading} className="mb-6 last:mb-0">
          <h2 className={heading}>{section.heading}</h2>
          {section.paragraphs.map((text) => (
            <p key={text} className="mb-3 last:mb-0 leading-relaxed">
              {text}
            </p>
          ))}
        </section>
      ))}
    </>
  );
}

function Others({ doc, className }: { doc: LegalDoc; className: string }) {
  return (
    <ul className="flex flex-wrap gap-x-6 gap-y-2">
      {LEGAL_LINKS.filter((link) => link.href !== doc.path).map((link) => (
        <li key={link.href}>
          <Link href={link.href} className={className}>
            {link.label}
          </Link>
        </li>
      ))}
    </ul>
  );
}

function Office({ doc }: { doc: LegalDoc }) {
  return (
    <Kit>
      <header className="mx-auto flex max-w-3xl flex-wrap items-center justify-between gap-4 px-4 pt-6">
        <Link href="/">
          <PixelText text="StockAnalyzer" size={3} />
        </Link>
        <Link href="/pricing" className="underline underline-offset-4">
          Pricing
        </Link>
      </header>
      <main className="mx-auto max-w-3xl px-4 py-8">
        <Panel>
          <h1 className="mb-4">
            <PixelText text={doc.title} size={3} />
          </h1>
          <Body doc={doc} heading="mb-2 text-xl font-bold" />
        </Panel>
      </main>
      <footer className="mx-auto flex max-w-3xl flex-wrap items-center justify-between gap-4 px-4 pb-8">
        <Others doc={doc} className="underline underline-offset-4" />
        <InterfaceSwitch to="classic" className="underline underline-offset-4" />
      </footer>
    </Kit>
  );
}

function Classic({ doc }: { doc: LegalDoc }) {
  const link = 'text-sm text-gray-600 underline underline-offset-4 hover:text-gray-900';
  return (
    <div className="min-h-screen bg-white text-gray-900">
      <nav className="border-b border-gray-100">
        <div className="mx-auto flex h-16 max-w-3xl items-center justify-between px-4">
          <Link href="/" className="text-lg font-bold tracking-tight">
            StockAnalyzer
          </Link>
          <Link href="/pricing" className="text-sm font-medium text-gray-600 hover:text-gray-900">
            Pricing
          </Link>
        </div>
      </nav>
      <main className="mx-auto max-w-3xl px-4 py-12 text-gray-700">
        <h1 className="mb-4 text-3xl font-bold text-gray-900">{doc.title}</h1>
        <Body doc={doc} heading="mb-2 text-lg font-semibold text-gray-900" />
      </main>
      <footer className="mx-auto flex max-w-3xl flex-wrap items-center justify-between gap-4 border-t border-gray-100 px-4 py-8">
        <Others doc={doc} className={link} />
        <InterfaceSwitch to="office" className={link} />
      </footer>
    </div>
  );
}

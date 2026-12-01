import Link from 'next/link';

export const metadata = { title: 'Account deleted | StockAnalyzer' };

export default function AccountDeletedPage() {
  return (
    <main className="bg-gray-950 text-white min-h-screen flex items-center justify-center p-6">
      <div className="glass-card p-8 max-w-md text-center space-y-4">
        <h1 className="text-2xl font-bold">Your account has been deleted</h1>
        <p className="text-gray-300">
          Any subscriptions were cancelled first. Copies in our backups are deleted as newer ones
          replace them, normally within 60 days.
        </p>
        <Link href="/" className="inline-block text-blue-400 hover:text-blue-300 underline">
          Go to the home page
        </Link>
      </div>
    </main>
  );
}

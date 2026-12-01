'use client';

import React, { useState } from 'react';

/**
 * A chart's figures as a table, for anyone who cannot see the chart or use a
 * mouse on it. They can be copied too.
 *
 * The rows are only added when it is opened: a year of prices is 250 rows.
 * The first cell of each row names it.
 */
export default function ChartTable({
  title,
  columns,
  rows,
}: {
  /** What the figures are, such as "Price history". */
  title: string;
  columns: string[];
  rows: string[][];
}) {
  const [isOpen, setIsOpen] = useState(false);

  return (
    <details
      className="mt-4 text-sm print:hidden"
      onToggle={(e) => setIsOpen(e.currentTarget.open)}
    >
      <summary className="cursor-pointer text-blue-400 hover:text-blue-300">
        Show as a table<span className="sr-only">: {title}</span>
      </summary>
      {isOpen && (
        // Focusable, so that it can be scrolled with the keyboard.
        <div
          className="mt-3 max-h-80 overflow-auto"
          tabIndex={0}
          role="region"
          aria-label={`${title} table`}
        >
          <table className="w-full text-left text-gray-200">
            <caption className="sr-only">{title}</caption>
            <thead>
              <tr>
                {columns.map((column) => (
                  <th key={column} scope="col" className="py-1.5 pr-4 font-medium text-gray-400">
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map(([name, ...values], row) => (
                <tr key={row} className="border-t border-white/5">
                  <th scope="row" className="py-1.5 pr-4 font-normal">
                    {name}
                  </th>
                  {values.map((value, column) => (
                    <td key={column} className="py-1.5 pr-4">
                      {value}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </details>
  );
}

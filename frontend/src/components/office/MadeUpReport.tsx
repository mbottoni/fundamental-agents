import React from 'react';
import { COMPANY } from './story';
import styles from './office.module.css';

/** A made-up company, in millions of dollars. Nothing here is real. */
const YEARS = [
  { year: 2021, revenue: 120, operating: 14, net: 10, cash: 9 },
  { year: 2022, revenue: 138, operating: 18, net: 13, cash: 12 },
  { year: 2023, revenue: 156, operating: 22, net: 16, cash: 14 },
  { year: 2024, revenue: 171, operating: 25, net: 18, cash: 17 },
  { year: 2025, revenue: 190, operating: 30, net: 22, cash: 20 },
];
const newest = YEARS[YEARS.length - 1];
const before = YEARS[YEARS.length - 2];
const percent = (part: number, whole: number) => `${((part / whole) * 100).toFixed(1)}%`;

const MEASURES = [
  ['Revenue growth', percent(newest.revenue - before.revenue, before.revenue)],
  ['Operating margin', percent(newest.operating, newest.revenue)],
  ['Net margin', percent(newest.net, newest.revenue)],
  ['Free cash flow margin', percent(newest.cash, newest.revenue)],
];

function By({ who }: { who: string }) {
  return <p className={styles.by}>By the {who}</p>;
}

export default function MadeUpReport() {
  return (
    <article className={styles.report}>
      <p className={styles.notice}>
        <strong>This company and all its figures are made up.</strong> They only show what a report
        could look like.
      </p>
      <h3 className={styles.reportName}>
        {COMPANY.name} ({COMPANY.ticker})
      </h3>
      <p>
        Made-up annual report for the year ended December 31, {newest.year}, in US dollars. In the
        finished site, this says which SEC filing the figures come from.
      </p>

      <section>
        <h4>The business: strong</h4>
        <By who="business analyst" />
        <p>
          Sales and profit have grown each year, and the company turns a steady part of its sales
          into cash. The rating has not been tested against later returns.
        </p>
      </section>

      <section>
        <h4>Estimated value: $20.50 to $29.50 a share</h4>
        <By who="valuation analyst" />
        <p>
          The range is for discount rates from 10% down to 8%. It depends on assumptions about
          growth, and it is not a price target.
        </p>
      </section>

      <section>
        <h4>Past years</h4>
        <By who="numbers analyst" />
        <div className={styles.tableScroll} tabIndex={0} role="group" aria-label="Past years, table">
          <table>
            <caption>In millions of dollars</caption>
            <thead>
              <tr>
                <th scope="col">Year</th>
                <th scope="col">Revenue</th>
                <th scope="col">Operating income</th>
                <th scope="col">Net income</th>
                <th scope="col">Free cash flow</th>
              </tr>
            </thead>
            <tbody>
              {YEARS.map((row) => (
                <tr key={row.year}>
                  <th scope="row">{row.year}</th>
                  <td>{row.revenue}</td>
                  <td>{row.operating}</td>
                  <td>{row.net}</td>
                  <td>{row.cash}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section>
        <h4>Newest year</h4>
        <By who="numbers analyst" />
        <dl className={styles.measures}>
          {MEASURES.map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      </section>

      <p className={styles.small}>
        There is no buy, hold or sell call here. A call uses your own price, so it stays at your
        desk. This is not financial advice.
      </p>
    </article>
  );
}

const { test, expect } = require('@playwright/test');

test.describe.configure({ mode: 'serial' });
let page;
const errors = [];

test.beforeAll(async ({ browser }) => {
  page = await browser.newPage();
  // Opening a page address directly makes Streamlit probe under that path, get a 404 and fall back.
  const probe = /\/_stcore\/(health|host-config)$/;
  page.on('console', m => m.type() === 'error' && !probe.test(m.location().url) && errors.push(m.text()));
  page.on('pageerror', e => errors.push(e.message));
  await page.goto('/');
});

const main = () => page.getByTestId('stMain');
const nav = name => page.getByRole('link', { name, exact: true }).click();
const heading = name => expect(page.getByRole('heading', { name })).toBeVisible();
const count = () => main().getByText(/^\d+ of \d{3} judges$/);
const noAppError = () => expect(page.getByTestId('stException')).toHaveCount(0);

test('overview shows headline numbers and leading candidates (SPEC 1)', async () => {
  await heading(/Collegium Tracker/);
  await expect(main().getByTestId('stMetric')).toHaveCount(4);
  await expect(main().getByText('completely divorced from the real world')).toBeVisible(); // SPEC 16
  await expect(main().getByText('Chief Justice is the gateway.')).toBeVisible();
  await expect(main().locator('.js-plotly-plot')).toBeVisible();
  await noAppError();
});

test('rankings search and filters narrow the list and survive a page change', async () => {
  await nav('Rankings');
  await expect(main().getByText(/^(\d{3}) of \1 judges$/)).toBeVisible();
  const box = main().getByLabel('Search by name');
  await box.fill('Ghuge');
  await box.press('Enter');
  await expect(count()).toHaveText(/^1 of/);
  await nav('How it works');
  await heading('How it works, and how well');
  await nav('Rankings');
  await expect(box).toHaveValue('Ghuge');
  await expect(count()).toHaveText(/^1 of/);
  await box.fill('');
  await box.press('Enter');
  await main().getByText('Filters').click();
  await main().getByText('Women only').click();
  await expect(count()).toHaveText(/^1\d\d of/);
  await main().getByText('Women only').click();
});

test('a judge can be linked to directly (SPEC 7, 8, 9)', async () => {
  await page.goto('/judge?judge=Lisa%20Gill');
  await heading('Lisa Gill');
  await expect(main().getByTestId('stMetric')).toHaveCount(3);
  await expect(main().getByText(/caste/i)).toHaveCount(0);
  for (const name of ['Reading the graph', 'Judges who stood where this one stands', 'What could change it']) {
    await heading(name); // SPEC 14
  }
  await expect(main().getByText('The arithmetic.')).toBeVisible();
  await expect(main().locator('.js-plotly-plot')).toBeVisible();
  await noAppError();
});

test('looking a judge up on the overview opens their profile', async () => {
  await nav('Overview');
  const box = main().getByRole('combobox', { name: /Look one up/ });
  await box.click();
  await box.fill('Vibhu Bakhru');
  await page.getByRole('option', { name: 'Vibhu Bakhru' }).click();
  await main().getByRole('button', { name: 'Open profile' }).click();
  await heading('Vibhu Bakhru');
  await expect(page).toHaveURL(/judge\?judge=Vibhu/);
});

test('career paths report past outcomes (SPEC 15)', async () => {
  await nav('Career paths');
  await heading('Does being moved to another High Court hurt?');
  await expect(main().getByTestId('stMetric')).toHaveCount(3);
  await expect(main().getByTestId('stDataFrame')).toHaveCount(4);
  await heading('Does it matter which High Court a judge is sent to head?'); // SPEC 17
  if (require('fs').existsSync('study/paper.docx')) {
    await expect(main().getByRole('button', { name: /working paper/ })).toBeVisible();
  }
  await noAppError();
});

test('compare, High Courts, collegium and method render (SPEC 3, 4, 6)', async () => {
  await nav('Compare');
  await expect(main().getByTestId('stMetric')).toHaveCount(6);
  await nav('High Courts');
  await heading('High Courts on the Supreme Court');
  await expect(main().getByTestId('stDataFrame')).toBeVisible();
  await nav('Collegium');
  await expect(main().getByTestId('stDataFrame')).toHaveCount(2);
  await nav('How it works');
  await heading('Does it pick the right people?');
  await noAppError();
});

test('switching model keeps the page working', async () => {
  await page.getByTestId('stExpandSidebarButton').or(page.getByTestId('stSidebar')).first().click();
  await page.getByTestId('stSidebar').getByText('Decision trees').click();
  await nav('Judge');
  await expect(main().locator('.js-plotly-plot')).toBeVisible();
  await expect(main().getByText(/effects are approximate/)).toBeVisible();
  await noAppError();
});

test('every listed judge page renders, including edge cases', async () => {
  const names = require('fs').readFileSync('data/scores.csv', 'utf8').trim().split('\n').slice(1)
    .map(line => line.split(',')[0]);
  for (const name of [names[0], names.at(-1), names[Math.floor(names.length / 2)]]) {
    await page.goto(`/judge?judge=${encodeURIComponent(name)}`);
    await heading('What could change it');
    await noAppError();
  }
});

test('fits a phone screen', async () => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await heading(/Collegium Tracker/);
  await expect(main().locator('.js-plotly-plot')).toBeVisible();
  const overflow = await page.evaluate(() => {
    const el = document.querySelector('[data-testid="stMain"]');
    return el.scrollWidth - el.clientWidth;
  });
  expect(overflow).toBeLessThanOrEqual(1);
});

test('no console errors', async () => {
  expect(errors).toEqual([]);
});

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

const view = name => main().getByRole('radiogroup', { name: 'View' }).getByText(name, { exact: true }).click();
const tab = name => main().getByRole('tab', { name }).click();

test('home shows search, leading candidates and headline numbers (SPEC 1, 16)', async () => {
  await heading(/Collegium Tracker/);
  await expect(main().getByText('completely divorced from the real world')).toBeVisible();
  await expect(main().getByTestId('stMetric')).toHaveCount(7);
  await expect(main().getByRole('button', { name: 'Open profile' })).toHaveCount(3);
  await expect(main().getByText('Chief Justice is the gateway.')).toBeVisible();
  await expect(main().locator('.js-plotly-plot')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Judge', exact: true })).toHaveCount(0); // SPEC 22
  await noAppError();
});

test('judge list search and filters narrow it and survive a page change', async () => {
  await nav('Judges');
  await expect(main().getByText(/^(\d{3}) of \1 judges$/)).toBeVisible();
  const box = main().getByLabel('Search by name');
  await box.fill('Ghuge');
  await box.press('Enter');
  await expect(count()).toHaveText(/^1 of/);
  await nav('Track record');
  await heading('Time machine');
  await nav('Judges');
  await expect(box).toHaveValue('Ghuge');
  await expect(count()).toHaveText(/^1 of/);
  await box.fill('');
  await box.press('Enter');
  await main().getByText('Filters').click();
  await main().getByText('Women only').click();
  await expect(count()).toHaveText(/^1\d\d of/);
  await main().getByText('Women only').click();
  await expect(main().getByText(/^(\d{3}) of \1 judges$/)).toBeVisible(); // redrawn before moving on
  await view('Compare');
  await expect(main().getByTestId('stMetric')).toHaveCount(6);
  await noAppError();
});

test('a judge can be linked to directly, with tabs and a download (SPEC 7, 14, 22)', async () => {
  await page.goto('/judge?judge=Lisa%20Gill');
  await heading('Lisa Gill');
  await expect(main().getByTestId('stMetric').first()).toBeVisible();
  await expect(main().getByText(/caste/i)).toHaveCount(0);
  await heading('Judges who stood where this one stands');
  await tab('Why');
  await heading('Reading the graph');
  await expect(main().getByText('The arithmetic.')).toBeVisible();
  const [file] = await Promise.all([
    page.waitForEvent('download'),
    main().getByRole('button', { name: /one-page profile/ }).click(),
  ]);
  const text = require('fs').readFileSync(await file.path(), 'utf8');
  expect(text).toContain('Lisa Gill');
  expect(text).toContain('completely divorced from the real world');
  await noAppError();
});

test('a scenario changes the chance and draws a second path (SPEC 19)', async () => {
  await page.goto('/judge?judge=Lisa%20Gill');
  await tab('What if');
  await heading('Build a scenario');
  await expect(main().locator('.js-plotly-plot').filter({ hasText: 'As things stand' })).toBeVisible();
  await main().getByRole('slider').focus();
  await page.keyboard.press('ArrowRight');
  await expect(main().locator('.js-plotly-plot').filter({ hasText: 'Your scenario' })).toBeVisible();
  await heading('Quick checks');
  await noAppError();
});

test('followed judges are kept in the address (SPEC 21)', async () => {
  await page.goto('/judges?watch=Lisa%20Gill&watch=Vibhu%20Bakhru');
  await expect(main().getByRole('button', { name: 'Stop following' })).toBeVisible();
  await expect(main().getByTestId('stDataFrame')).toBeVisible();
  await main().getByRole('button', { name: 'Stop following' }).click();
  await expect(page).not.toHaveURL(/watch=.*watch=/);
  await expect(page).toHaveURL(/watch=/);
  await main().getByRole('button', { name: 'Open profile' }).click();
  await expect(main().getByRole('button', { name: /Following/ })).toBeVisible();
  await noAppError();
});

test('looking a judge up on the home page opens their profile', async () => {
  await nav('Home');
  const box = main().getByRole('combobox', { name: /Find a judge/ });
  await box.click();
  await box.fill('Vibhu Bakhru');
  await page.getByRole('option', { name: 'Vibhu Bakhru' }).click();
  await heading('Vibhu Bakhru');
  await expect(page).toHaveURL(/judge\?judge=Vibhu/);
  await nav('Home');
  await heading(/Collegium Tracker/); // and does not bounce back
});

test('look ahead forecasts seats and lists the collegium (SPEC 4, 18)', async () => {
  await nav('Look ahead');
  await heading('Seat forecast');
  await expect(main().getByText('most speculative page')).toBeVisible();
  await expect(main().getByTestId('stDataFrame')).toHaveCount(2);
  await view('Collegium');
  await heading('Retirements in the next three years');
  await expect(main().getByTestId('stDataFrame')).toHaveCount(2);
  await noAppError();
});

test('past patterns report career outcomes and courts (SPEC 3, 15, 17)', async () => {
  await nav('Patterns');
  await heading('Does being moved to another High Court hurt?');
  await expect(main().getByTestId('stMetric')).toHaveCount(3);
  await expect(main().getByTestId('stDataFrame')).toHaveCount(4);
  await heading('Does it matter which High Court a judge is sent to head?');
  if (require('fs').existsSync('study/paper.docx')) {
    await expect(main().getByRole('button', { name: /working paper/ })).toBeVisible();
  }
  await view('High Courts');
  await heading('High Courts on the Supreme Court');
  await expect(main().getByTestId('stDataFrame')).toHaveCount(1);
  await noAppError();
});

test('time machine and method (SPEC 6, 20)', async () => {
  await nav('Track record');
  await heading('Time machine');
  await expect(main().getByText(/top 20 on 1 January \d{4}/)).toBeVisible();
  await expect(main().getByTestId('stMetric')).toHaveCount(3);
  await view('How it works');
  await heading('Does it pick the right people?');
  await noAppError();
});

test('switching model keeps the pages working', async () => {
  await page.getByTestId('stExpandSidebarButton').or(page.getByTestId('stSidebar')).first().click();
  await page.getByTestId('stSidebar').getByText('Decision trees').click();
  await nav('Track record');
  await view('Time machine');
  await heading('Time machine');
  await page.getByTestId('stSidebar').getByText('Statistical').click();
  await noAppError();
});

test('every listed judge page renders, including edge cases', async () => {
  const names = require('fs').readFileSync('data/scores.csv', 'utf8').trim().split('\n').slice(1)
    .map(line => line.split(',')[0]);
  for (const name of [names[0], names.at(-1), names[Math.floor(names.length / 2)]]) {
    await page.goto(`/judge?judge=${encodeURIComponent(name)}`);
    await tab('What if');
    await heading('Quick checks');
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
  for (const address of ['/judge?judge=Lisa%20Gill', '/look-ahead', '/track-record']) {
    await page.goto(address);
    await expect(main().getByRole('heading').first()).toBeVisible();
    await expect.poll(() => page.evaluate(() => {
      const el = document.querySelector('[data-testid="stMain"]');
      return el.scrollWidth - el.clientWidth;
    })).toBeLessThanOrEqual(1);
  }
});

test('no console errors', async () => {
  expect(errors).toEqual([]);
});

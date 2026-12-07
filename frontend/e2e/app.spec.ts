// The app as a reader meets it, against the fake API: an empty graph invites a folder; a
// question gathers folders, its answer's citation opens the cited document; the tree answers to
// the keyboard; the graph is reset only once the word is typed.
import fs from 'node:fs';
import path from 'node:path';
import { expect, test } from '@playwright/test';
import { fakeApi } from './fake-api';

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('lang', 'ko'));
});

test('an empty graph invites a folder or the samples', async ({ page }) => {
  await fakeApi(page, { empty: true });
  await page.goto('/');
  await expect(page.getByText('문서 폴더를 끌어다 놓으세요')).toBeVisible();
  await expect(page.getByRole('button', { name: '샘플 문서로 체험' })).toBeVisible();
});

test('a question gathers folders and the answer opens what it cites', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto('/');
  await page.getByRole('textbox', { name: '문서에 대해 질문하세요' }).fill('시험 압력은?');
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/\/c\/t1$/);
  await expect.poll(() => fake.asked).toEqual(['시험 압력은?']);

  const tree = page.getByRole('tree');
  // The found document opens on its linked one; that one's own folder starts closed (+1).
  await expect(tree.getByRole('treeitem')).toHaveCount(2);
  await expect(tree.getByText('인용됨')).toBeVisible();
  await expect(tree.getByText('+1')).toBeVisible();

  // A table the answer writes is a table, not its Markdown.
  await expect(page.getByRole('columnheader', { name: '기준' })).toBeVisible();
  await expect(page.getByText('|---|')).toHaveCount(0);

  // The answer cites the spec: it is selected in the folders and shown on the right.
  await page.getByRole('button', { name: 'SPEC-1_가상 규격서.docx' }).click();
  await expect(tree.getByRole('treeitem', { selected: true })).toContainText('SPEC-1_가상 규격서');
  await expect(page.getByRole('heading', { name: 'SPEC-1_가상 규격서' })).toBeVisible();
  await expect(page.getByLabel('미리보기').locator('blockquote')).toHaveText('시험 압력은 1.0 MPa이다.');

  // The keyboard walks the tree.
  await tree.getByRole('treeitem').first().focus();
  await page.keyboard.press('ArrowDown');
  await expect(tree.getByRole('treeitem').nth(1)).toBeFocused();
  await page.keyboard.press('ArrowRight');
  await expect(tree.getByRole('treeitem')).toHaveCount(3);
  await page.keyboard.press('ArrowRight');
  await expect(tree.getByRole('treeitem').nth(2)).toBeFocused();
  await page.keyboard.press('ArrowLeft');
  await expect(tree.getByRole('treeitem').nth(1)).toBeFocused();
  await page.keyboard.press('ArrowLeft');
  await page.keyboard.press('ArrowLeft');
  await expect(tree.getByRole('treeitem').first()).toBeFocused();
});

test('a citation takes the preview back to its passage, however far the reader moved', async ({ page }) => {
  await fakeApi(page);
  await page.goto(`/?q=${encodeURIComponent('시험 압력은?')}&k=5`);
  const cite = page.getByRole('button', { name: 'SPEC-1_가상 규격서.docx' });
  await cite.click();
  const tabs = page.getByLabel('미리보기').getByRole('tab');
  // The spec's passage is on its second page.
  await expect(tabs.nth(1)).toHaveAttribute('aria-selected', 'true');
  await tabs.nth(0).click();
  await expect(tabs.nth(0)).toHaveAttribute('aria-selected', 'true');
  await cite.click();
  await expect(tabs.nth(1)).toHaveAttribute('aria-selected', 'true');
});

test('a passage count chosen in the box is what the next turn asks with', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto(`/?q=${encodeURIComponent('시험 압력은?')}&k=5`);
  await expect(page.getByRole('tree')).toBeVisible();
  await page.getByRole('combobox', { name: '문서', exact: true }).selectOption('10');
  await page.getByRole('textbox', { name: '문서에 대해 질문하세요' }).fill('유지 시간은?');
  await page.keyboard.press('Enter');
  await expect.poll(() => fake.topK).toEqual([5, 10]);
});

test('the passage count chosen on the home box carries into the follow-up box', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto(`/?q=${encodeURIComponent('시험 압력은?')}&k=15`);
  await expect(page.getByRole('tree')).toBeVisible();
  await expect(page.getByRole('combobox', { name: '문서', exact: true })).toHaveValue('15');
  await page.getByRole('textbox', { name: '문서에 대해 질문하세요' }).fill('유지 시간은?');
  await page.keyboard.press('Enter');
  await expect.poll(() => fake.topK).toEqual([15, 15]);
  // opened again, the conversation asks with the count it was last asked with
  await page.reload();
  await expect(page.getByRole('combobox', { name: '문서', exact: true })).toHaveValue('15');
});

test('no period is chosen beside the box: a period the question names steers the search', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto('/');
  await expect(page.getByRole('combobox', { name: '기간' })).toHaveCount(0);
  await page.getByRole('textbox', { name: '문서에 대해 질문하세요' }).fill('지난달 유지 시간은?');
  await page.keyboard.press('Enter');
  await expect.poll(() => fake.turns.at(-1)?.question).toBe('지난달 유지 시간은?');
  expect(fake.turns.at(-1)?.period).toEqual({});
  await expect(page.getByRole('combobox', { name: '기간' })).toHaveCount(0);
});

test('a reload shows what was found and answered without asking again', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto(`/?q=${encodeURIComponent('시험 압력은?')}&k=5`);
  await expect(page.getByRole('button', { name: 'SPEC-1_가상 규격서.docx' })).toBeVisible();
  expect([fake.asked.length, fake.answered]).toEqual([1, 1]);
  await page.reload();
  await expect(page.getByRole('button', { name: 'SPEC-1_가상 규격서.docx' })).toBeVisible();
  await expect(page.getByRole('tree')).toBeVisible();
  expect([fake.asked.length, fake.answered]).toEqual([1, 1]);
});

test('a conversation goes on: a follow-up is its next turn, and each citation moves the preview', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto(`/?q=${encodeURIComponent('시험 압력은?')}&k=5`);
  await expect(page.getByRole('tree')).toBeVisible();
  await page.getByRole('textbox', { name: '문서에 대해 질문하세요' }).fill('유지 시간은?');
  await page.keyboard.press('Enter');
  await expect(page.getByRole('article')).toHaveCount(2);
  expect(fake.turns.map((turn) => turn.question)).toEqual(['시험 압력은?', '유지 시간은?']);
  // Each turn keeps the graph's fingerprint it was asked of.
  expect(fake.turns.every((turn) => !!turn.stamp)).toBe(true);
  // The conversation is listed under its first question.
  await expect(page.getByRole('complementary', { name: '대화' }).getByRole('link', { name: '시험 압력은?' })).toBeVisible();

  const first = page.getByRole('article').first();
  await first.getByRole('button', { name: 'PROC-2_가상 절차서.docx' }).click();
  await expect(page.getByRole('heading', { name: 'PROC-2_가상 절차서' })).toBeVisible();
  await first.getByRole('button', { name: 'SPEC-1_가상 규격서.docx' }).click();
  await expect(page.getByRole('heading', { name: 'SPEC-1_가상 규격서' })).toBeVisible();

  // The check's marks: ✓ beside what the sources bear out, ⚠ opening what they say instead.
  await expect(first.getByRole('img', { name: '근거가 받쳐 줍니다' })).toBeVisible();
  await first.getByRole('button', { name: '근거와 다릅니다' }).click();
  await expect(first.getByText('근거가 말하는 것')).toBeVisible();
  await expect(first.locator('dd', { hasText: '유지 시간은 10분이다.' })).toBeVisible();
});

test('“ask only this” puts the document in the scope, and the next turn asks about it alone', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto(`/?q=${encodeURIComponent('시험 압력은?')}&k=5`);
  await page.getByRole('treeitem').first().getByRole('button', { name: '문서 작업' }).click();
  await page.getByRole('menuitem', { name: '이 문서만 계속 묻기' }).click();
  const scope = page.getByRole('group', { name: '질문 범위' });
  await expect(scope).toContainText('PROC-2_가상 절차서');
  await page.getByRole('textbox', { name: '문서에 대해 질문하세요' }).fill('유지 시간은?');
  await page.keyboard.press('Enter');
  await expect.poll(() => fake.turns.map((turn) => turn.only)).toEqual([null, ['proc']]);
  // Its × gives the conversation every document again: no chip is left.
  await scope.getByRole('button', { name: /범위에서 빼기/ }).click();
  await expect(scope).not.toContainText('PROC-2_가상 절차서');
  await expect.poll(() => fake.threads.t1.scope).toBeNull();
});

test('a reply that cannot be read still shows the turn the server kept', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto(`/?q=${encodeURIComponent('시험 압력은?')}&k=5`);
  await expect(page.getByRole('tree')).toBeVisible();
  // The server keeps the turn; what reaches the page is cut off mid-word.
  await page.route('**/v1/threads/t1/turns', async (route) => {
    fake.threads.t1.turns.push({ question: '유지 시간은?', scope: null, exclude: null, answer: null, stamp: null, asked_at: 3, error: null,
      found: { sources: [], queries: ['유지 시간은?'], text_only: false } });
    await route.fulfill({ status: 200, contentType: 'text/event-stream', body: 'event: searched\ndata: {"sources": [\n\n' });
  });
  await page.getByRole('textbox', { name: '문서에 대해 질문하세요' }).fill('유지 시간은?');
  await page.keyboard.press('Enter');
  await expect(page.getByText('관련 문서 없음')).toBeVisible();
});

test('“ask again without this” leaves the document out of that turn alone', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto(`/?q=${encodeURIComponent('시험 압력은?')}&k=5`);
  await page.getByRole('treeitem').first().getByRole('button', { name: '문서 작업' }).click();
  await page.getByRole('menuitem', { name: '이 문서를 빼고 다시 묻기' }).click();
  await expect.poll(() => fake.turns.map((turn) => [turn.question, turn.exclude])).toEqual(
    [['시험 압력은?', null], ['시험 압력은?', ['proc']]]);
  await expect(page.getByText('관련 문서 없음')).toBeVisible();
  // The conversation still asks about every document: no document chip.
  await expect(page.getByRole('group', { name: '질문 범위' })).not.toContainText('PROC-2_가상 절차서');
  expect(fake.threads.t1.scope).toBeNull();
  // That turn asked again still leaves the document out.
  await page.getByRole('button', { name: '더 넓게 찾기' }).click();
  await expect.poll(() => fake.turns[2]?.exclude).toEqual(['proc']);
  await expect(page.getByText('관련 문서 없음')).toHaveCount(2);
  await page.getByRole('textbox', { name: '문서에 대해 질문하세요' }).fill('유지 시간은?');
  await page.keyboard.press('Enter');
  await expect.poll(() => fake.turns[3]?.exclude).toBeNull();
});

test('a file dropped in a mail workspace is asked in another, opened first', async ({ page }) => {
  const fake = await fakeApi(page, { mailWorkspace: true });
  await page.goto(`/?q=${encodeURIComponent('시험 압력은?')}&k=5`);
  await expect(page).toHaveURL(/\/c\/t1$/);
  const dropped = await page.evaluateHandle(() => {
    const data = new DataTransfer();
    const file = new File(['x'], 'Spec.docx');
    Object.defineProperty(file, 'pywebviewFullPath', { value: '/Users/me/Spec.docx' });
    data.items.add(file);
    return data;
  });
  await page.getByRole('form', { name: '질문 입력' }).dispatchEvent('drop', { dataTransfer: dropped });
  await page.getByRole('button', { name: '‘Default’에서 묻기' }).click();
  await expect(page).toHaveURL(/\/c\/t2$/);
  expect(fake.opened).toEqual(['default']);
  expect(fake.threads.t2).toMatchObject({ workspace: 'default', scope: ['spec'] });
});

test('files dropped in the app window are found, built when no graph holds them, then asked about', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto(`/?q=${encodeURIComponent('시험 압력은?')}&k=5`);
  await expect(page.getByRole('tree')).toBeVisible();
  const drop = async (paths: string[]) => {
    const dropped = await page.evaluateHandle((all) => {
      const data = new DataTransfer();
      for (const full of all) {
        const file = new File(['x'], full.split('/').pop()!);
        Object.defineProperty(file, 'pywebviewFullPath', { value: full });
        data.items.add(file);
      }
      return data;
    }, paths);
    await page.getByRole('form', { name: '질문 입력' }).dispatchEvent('drop', { dataTransfer: dropped });
  };
  await drop(['/Users/me/New Report.pptx']);
  await expect.poll(() => fake.boxDrive).toEqual([['/Users/me/New Report.pptx']]);
  const scope = page.getByRole('group', { name: '질문 범위' });
  await expect(scope).toContainText('가상 보고', { timeout: 10_000 });
  expect(fake.scoped.length).toBe(2); // found again once built

  // One held by another workspace is asked there, in a conversation of its own.
  await drop(['/Users/me/Spec.docx', '/Users/me/Audit.docx']);
  await expect(scope).toContainText('SPEC-1_가상 규격서');
  await page.getByRole('button', { name: '거기서 묻기' }).click();
  await expect(page).toHaveURL(/\/c\/t2$/);
  await expect(page.getByText('이 대화는 ‘Invented audits’ 워크스페이스에 묻습니다')).toBeVisible();
});

test('the right-click window builds the picked file, asks about it, fades, pins and hands over', async ({ page }) => {
  const fake = await fakeApi(page);
  fake.threads.t9 = { id: 't9', title: '', scope: [], workspace: 'default', turns: [], created_at: 1, updated_at: 1 };
  // The window's own bridge (graphme/ask_window.py MiniApi): the picked paths never in the address.
  await page.addInitScript(() => {
    const said: unknown[] = [];
    (window as unknown as { said: unknown[] }).said = said;
    (window as unknown as { pywebview: unknown }).pywebview = { api: {
      paths: async () => ['/Users/me/New Report.pptx'],
      pin: async (on: boolean) => { said.push(['pin', on]); },
      opacity: async () => 0.9,
      set_opacity: async (value: number) => { said.push(['opacity', value]); },
      open_main: async (id: string) => { said.push(['main', id]); },
    } };
  });
  await page.goto('/mini/t9');
  await expect.poll(() => fake.boxDrive).toEqual([['/Users/me/New Report.pptx']]);
  const scope = page.getByRole('group', { name: '질문 범위' });
  await expect(scope).toContainText('가상 보고', { timeout: 10_000 });
  expect(fake.threads.t9.scope).toEqual(['deck']);
  await page.getByRole('textbox').fill('시험 압력은?');
  await page.keyboard.press('Enter');
  await expect.poll(() => fake.turns.at(-1)?.only).toEqual(['deck']);
  const slider = page.getByRole('slider', { name: '창 불투명도' });
  await expect(slider).toHaveValue('90'); // as the window kept it
  await slider.fill('60');
  await page.getByRole('button', { name: '다른 창 위에 떠 있기' }).click();
  await page.getByRole('button', { name: '메인 창에서 열기' }).click();
  expect(await page.evaluate(() => (window as unknown as { said: unknown[] }).said)).toEqual([['opacity', 0.6], ['pin', false], ['main', 't9']]);
});

test('the right-click window turns while it builds, and on Windows its header is the title bar', async ({ page }) => {
  const fake = await fakeApi(page);
  fake.threads.t9 = { id: 't9', title: '', scope: [], workspace: 'default', turns: [], created_at: 1, updated_at: 1 };
  await page.addInitScript(() => {
    const said: unknown[] = [];
    (window as unknown as { said: unknown[] }).said = said;
    (window as unknown as { pywebview: unknown }).pywebview = { api: {
      paths: async () => ['/Users/me/New Report.pptx'],
      pin: async () => {}, opacity: async () => 1, set_opacity: async () => {}, open_main: async () => {},
      // graphme/window_chrome.py: the window gave its frame to the page
      chrome: async () => true, maximized: async () => false,
      minimize: async () => { said.push('minimize'); },
      toggle_maximize: async () => { said.push('maximize'); return true; },
      close: async () => { said.push('close'); },
    } };
  });
  await page.goto('/mini/t9');
  const building = page.getByRole('status').filter({ hasText: '놓은 파일을 그래프에 넣는 중' });
  await expect(building).toBeVisible();
  await expect(building.locator('svg.animate-spin')).toBeVisible();
  await expect(page.locator('header.app-drag')).toBeVisible();
  await page.getByRole('button', { name: '최소화' }).click();
  await page.getByRole('button', { name: '닫기' }).click();
  expect(await page.evaluate(() => (window as unknown as { said: unknown[] }).said)).toEqual(['minimize', 'close']);
});

test('a picked file its build could not read says why, not that the graph holds nothing', async ({ page }) => {
  const why = 'Broken Scan.pdf: the model server turned the request down (401) -- check the key and the model in Manage › Keys and model';
  const fake = await fakeApi(page, { jobs: [{ id: 'bx', kind: 'build', state: 'done', done: 1, total: 1, source: 'Box Drive',
    failed: [why], documents: 0, known: 0, carried: 0, links: 0, skipped: 0, embedded: 0, error: null }] });
  fake.threads.t9 = { id: 't9', title: '', scope: [], workspace: 'default', turns: [], created_at: 1, updated_at: 1 };
  await page.addInitScript(() => {
    (window as unknown as { pywebview: unknown }).pywebview = { api: {
      paths: async () => ['/Users/me/Broken Scan.pdf'],
      pin: async () => {}, opacity: async () => 1, set_opacity: async () => {}, open_main: async () => {},
    } };
  });
  await page.goto('/mini/t9');
  await expect(page.getByText(why, { exact: false })).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText('놓은 파일 중 그래프에 있는 문서가 없습니다')).toHaveCount(0);
});

test('a file the right-click window finds in another workspace is asked there, once', async ({ page }) => {
  const fake = await fakeApi(page);
  fake.threads.t9 = { id: 't9', title: '', scope: [], workspace: 'default', turns: [], created_at: 1, updated_at: 1 };
  // The window hands the same paths to every page it loads.
  await page.addInitScript(() => {
    (window as unknown as { pywebview: unknown }).pywebview = { api: {
      paths: async () => ['/Users/me/Spec.docx', '/Users/me/Audit.docx'],
      pin: async () => {}, opacity: async () => 1, set_opacity: async () => {}, open_main: async () => {},
    } };
  });
  await page.goto('/mini/t9');
  await page.getByRole('button', { name: '거기서 묻기' }).click();
  await expect(page).toHaveURL(/\/mini\/t2$/);
  await expect(page.getByText('이 대화는 ‘Invented audits’ 워크스페이스에 묻습니다')).toBeVisible();
  await page.waitForTimeout(1000); // a page that asked its paths again would move on by now
  await expect(page).toHaveURL(/\/mini\/t2$/);
  expect(Object.keys(fake.threads)).toEqual(['t9', 't2']);
});

test('the graph is reset only once the word is typed', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto('/manage/danger');
  const reset = page.getByRole('button', { name: '그래프 초기화' });
  await expect(reset).toBeDisabled();
  await page.getByLabel(/확인하려면 ‘초기화’/).fill('초기화');
  await reset.click();
  await expect.poll(() => fake.reset).toBe(1);
});

test('the library lists the graph with each file’s date', async ({ page }) => {
  await fakeApi(page);
  await page.goto('/manage');
  await expect(page.getByRole('link', { name: /PROC-2_가상 절차서/ })).toBeVisible();
  await expect(page.getByText('그래프에 있음 · 3')).toBeVisible();
});

test('a found document folds its versions: “+1 버전” opens them with the latest marked, and closes', async ({ page }) => {
  await fakeApi(page, { versions: true });
  await page.goto('/');
  await page.getByRole('textbox', { name: '문서에 대해 질문하세요' }).fill('시험 압력은?');
  await page.keyboard.press('Enter');
  const tree = page.getByRole('tree');
  const more = tree.getByRole('button', { name: '+1 버전' });
  await expect(more).toHaveAttribute('aria-expanded', 'false');
  await expect(tree.getByText('최신: PROC-2_가상 절차서 개정')).toBeVisible();
  await more.click();
  await expect(more).toHaveAttribute('aria-expanded', 'true');
  const listed = tree.getByRole('listitem').filter({ hasText: 'PROC-2_가상 절차서 개정' });
  await expect(listed.getByText('최신', { exact: true })).toBeVisible();
  await expect(listed.getByRole('button', { name: '묶지 않기' })).toHaveCount(0); // ungrouped where the graph is looked after
  await more.click();
  await expect(listed).toHaveCount(0);
});

test('the library shows a family as one row, and an ungrouped version gets its own', async ({ page }) => {
  const fake = await fakeApi(page, { versions: true });
  await page.goto('/manage');
  await expect(page.getByRole('link', { name: /PROC-2_가상 절차서 개정/ })).toHaveCount(0);
  await expect(page.getByText('그래프에 있음 · 4')).toBeVisible(); // documents, not rows
  await page.getByRole('button', { name: '+1 버전' }).click();
  await page.getByRole('button', { name: '묶지 않기' }).click();
  // asked first, in the app's own dialog naming the file
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByText('PROC-2_가상 절차서 개정.docx')).toBeVisible();
  expect(fake.ungrouped).toEqual([]);
  await dialog.getByRole('button', { name: '묶지 않기' }).click();
  await expect.poll(() => fake.ungrouped).toEqual(['proc-new']);
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole('link', { name: /PROC-2_가상 절차서 개정/ })).toBeVisible();
  await expect(page.getByRole('button', { name: '+1 버전' })).toHaveCount(0);
});

test('a search stopped says so and can be asked again', async ({ page }) => {
  await fakeApi(page, { slow: 3000 });
  await page.goto(`/?q=${encodeURIComponent('시험 압력은?')}&k=5`);
  await page.getByRole('button', { name: '중지' }).click();
  await expect(page.getByText('찾기를 멈췄습니다')).toBeVisible();
  await page.getByRole('button', { name: '다시 찾기' }).click();
  await expect(page.getByRole('tree').last()).toBeVisible({ timeout: 10_000 });
});

test('a passage count out of range is asked with the default', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto(`/?q=${encodeURIComponent('시험 압력은?')}&k=999`);
  await expect(page.getByRole('tree')).toBeVisible();
  expect(fake.topK).toEqual([5]);
});

test('with no document chosen, nothing can be downloaded', async ({ page }) => {
  await fakeApi(page);
  await page.goto('/manage/export');
  await page.getByRole('button', { name: '모두 해제' }).click();
  await page.getByText('고급').click();
  for (const name of ['묶음 받기 (.zip)', 'Cypher', 'JSON']) {
    await expect(page.getByText(name, { exact: true })).not.toHaveAttribute('href', /.+/);
  }
  await expect(page.getByRole('button', { name: '.dump 만들기' })).toBeDisabled();
});

test('a key is put in on the settings page and never shown back', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto('/');
  await expect(page.getByRole('alert')).toContainText('The LLM API key is empty');
  await page.getByRole('link', { name: '설정 열기' }).click();
  await page.getByLabel('OpenAI API 키').fill('sk-test-abcd');
  await page.getByRole('button', { name: '저장' }).click();
  await expect(page.getByRole('status')).toHaveText('저장했습니다');
  expect(fake.saved).toEqual([{ OPENAI_API_KEY: 'sk-test-abcd' }]);
  await expect(page.getByText('설정됨 · …abcd')).toBeVisible();
  await expect(page.getByLabel('OpenAI API 키')).toHaveValue('');
});

test('choosing Anthropic asks for its key on the same save', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto('/');
  await page.getByRole('link', { name: '설정 열기' }).click();
  await expect(page.getByLabel('Anthropic API 키')).toHaveCount(0);
  // Who answers is an advanced setting; chosen there, its key appears beside the others.
  await expect(page.getByLabel('채팅 제공자')).toBeHidden();
  await page.getByText('고급 설정').click();
  await page.getByLabel('채팅 제공자').selectOption('anthropic');
  await expect(page.getByText('채팅용', { exact: true })).toBeVisible();
  await page.getByLabel('Anthropic API 키').fill('sk-ant-test-abcd');
  await page.getByRole('button', { name: '저장' }).click();
  await expect(page.getByRole('status')).toHaveText('저장했습니다');
  expect(fake.saved).toEqual([{ GRAPHME_PROVIDER: 'anthropic', ANTHROPIC_API_KEY: 'sk-ant-test-abcd' }]);
});

test('the search model is chosen from two, each saying whether it is installed', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto('/manage/settings');
  const general = page.getByRole('radio', { name: /공용/ });
  const korean = page.getByRole('radio', { name: /한국어/ });
  await expect(general).toBeChecked();
  await expect(page.getByTestId('search-model-general')).toContainText('설치 중 50%');
  await expect(page.getByTestId('search-model-korean')).toContainText('설치됨');
  // The one not in use can be removed, then installed again.
  await page.getByTestId('search-model-korean').getByRole('button', { name: '삭제' }).click();
  await expect(page.getByTestId('search-model-korean')).toContainText('설치 안 됨');
  await page.getByTestId('search-model-korean').getByRole('button', { name: '설치' }).click();
  expect(fake.removed).toEqual(['korean']);
  expect(fake.installed).toEqual(['korean']);
  // Choosing one is saved at once; the one in use is never offered for removal.
  await korean.check();
  await expect.poll(() => fake.saved).toEqual([{ GRAPHME_EMBEDDING_PROVIDER: 'korean' }]);
  await expect(korean).toBeChecked();
  await expect(page.getByTestId('search-model-korean').getByRole('button', { name: '삭제' })).toHaveCount(0);
});

test('subscription accounts stay closed until the risk is acknowledged, then sign in and are chosen', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto('/manage/settings');
  // The acknowledgement is given only beside the risk it accepts, never as a raw field.
  await expect(page.locator('code', { hasText: 'GRAPHME_SUBSCRIPTION_ACCEPTED' })).toHaveCount(0);
  const section = page.getByTestId('subscription-section');
  await expect(section).not.toHaveAttribute('open', '');
  await section.getByText('구독 계정', { exact: true }).click();
  await expect(section).toContainText('계정을 잃어도 되는 것');
  await expect(section.getByRole('link', { name: 'CLIProxyAPI' })).toHaveAttribute('href', 'https://github.com/router-for-me/CLIProxyAPI');
  await expect(section.getByRole('link', { name: '라이선스' })).toHaveAttribute('href', 'https://github.com/router-for-me/CLIProxyAPI/blob/main/LICENSE');
  await expect(section.getByRole('button', { name: /로그인/ })).toHaveCount(0);
  await section.getByRole('checkbox', { name: /위험을 이해/ }).click();
  await expect.poll(() => fake.saved).toContainEqual({ GRAPHME_SUBSCRIPTION_ACCEPTED: 'true' });
  await expect(section.getByRole('button', { name: /로그인/ })).toHaveCount(3);
  const puts = fake.saved.length;
  await section.getByRole('button', { name: 'Claude 로그인' }).click();
  await expect(section.getByText('claude-invented@test')).toBeVisible();
  // A button in the section is not the settings form's submit.
  await page.waitForTimeout(300);
  await expect(page.getByText('저장했습니다')).toHaveCount(0);
  expect(fake.saved.length).toBe(puts);
  await section.getByRole('button', { name: '로그아웃' }).click();
  await expect(section.getByText('claude-invented@test')).toHaveCount(0);
  await page.waitForTimeout(300);
  await expect(page.getByText('저장했습니다')).toHaveCount(0);
  expect(fake.saved.length).toBe(puts);
  await section.getByRole('button', { name: 'Claude 로그인' }).click();
  await expect(section.getByText('claude-invented@test')).toBeVisible();
  // Nothing runs the program before it is chosen, so it lists no model yet: the default is offered.
  const model = section.getByRole('combobox', { name: '모델' });
  await expect(model).toHaveValue('claude-haiku-5-5');
  await expect(model.locator('option')).toHaveCount(1);
  await section.getByRole('button', { name: '구독 계정 사용' }).click();
  await expect.poll(() => fake.saved).toContainEqual({ GRAPHME_PROVIDER: 'subscription', GRAPHME_MODEL: 'claude-haiku-5-5' });
  await expect(section.getByText('구독 계정을 쓰는 중')).toBeVisible();
  // Chosen, the program runs and lists its models; the saved one stays chosen.
  await expect(model.locator('option')).toHaveCount(2);
  await expect(model).toHaveValue('claude-haiku-5-5');
  await expect(section.getByRole('button', { name: '제거' })).toBeDisabled();
  // The acknowledgement stays while the provider rests on it.
  await expect(section.getByRole('checkbox', { name: /위험을 이해/ })).toBeDisabled();
});

test('a failed install of the subscription program can be tried again', async ({ page }) => {
  await fakeApi(page, { installFails: 1 });
  await page.goto('/manage/settings');
  const section = page.getByTestId('subscription-section');
  await section.getByText('구독 계정', { exact: true }).click();
  await section.getByRole('checkbox', { name: /위험을 이해/ }).click();
  await expect(section.getByRole('alert')).toContainText('checksum does not match');
  await expect(section.getByRole('button', { name: /로그인/ })).toHaveCount(0);
  await section.getByRole('button', { name: '다시 설치' }).click();
  await expect(section.getByRole('button', { name: /로그인/ })).toHaveCount(3);
  await expect(section.getByRole('button', { name: '다시 설치' })).toHaveCount(0);
});

test('an MCP client is connected with one command, and reads only the workspaces switched on', async ({ page, context }) => {
  const fake = await fakeApi(page);
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto('/manage/settings');
  await expect(page.getByText('claude mcp add graph-me-maybe -- graphme mcp')).toBeVisible();
  await page.getByRole('button', { name: '복사' }).click();
  await expect(page.getByRole('button', { name: '복사했습니다' })).toBeVisible();
  // Switched on only after the notice that what it takes goes to the client's model.
  await page.getByRole('checkbox', { name: 'Invented audits' }).click();
  await expect(page.getByRole('dialog')).toContainText('클라이언트가 쓰는 모델');
  await page.getByRole('button', { name: '취소' }).click();
  expect(fake.workspaces.items[1].mcp).toBe(false);
  await page.getByRole('checkbox', { name: 'Invented audits' }).click();
  await page.getByRole('button', { name: '켜기' }).click();
  await expect.poll(() => fake.workspaces.items[1].mcp).toBe(true);
  await expect(page.getByRole('checkbox', { name: 'Invented audits' })).toBeChecked();
  await expect(page.getByRole('checkbox', { name: 'Default' })).not.toBeChecked();
  // Said once: the next workspace is switched on at once.
  await page.getByRole('checkbox', { name: 'Default' }).click();
  await expect.poll(() => fake.workspaces.items[0].mcp).toBe(true);
  await expect(page.getByRole('dialog')).toHaveCount(0);
  // Changes are a switch of their own, off until switched on.
  await page.getByRole('checkbox', { name: /변경 허용/ }).click();
  await expect.poll(() => fake.workspaces.mcp_changes).toBe(true);
  // Off for all: every workspace refused, each one's own setting kept.
  await page.getByRole('checkbox', { name: /MCP 사용/ }).click();
  await expect.poll(() => fake.workspaces.mcp_enabled).toBe(false);
  await expect(page.getByRole('checkbox', { name: 'Invented audits' })).toBeDisabled();
});

test('Box folders are browsed, picked and read into the graph', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto('/manage/box');
  await expect(page.getByRole('heading', { name: 'Box', exact: true })).toBeVisible();
  await page.getByTestId('box-api').getByRole('checkbox', { name: 'Specs' }).check();
  await expect.poll(() => fake.box.picked).toEqual([{ type: 'folder', id: '10', name: 'Specs' }]);
  // A folder opens a level down; the way back is the path above the list.
  await page.getByTestId('box-api').getByRole('row', { name: /Specs/ }).dblclick();
  await expect(page.getByText('Valve Spec.docx')).toBeVisible();
  await page.getByRole('button', { name: 'All Files' }).click();
  await expect(page.getByText('Leak Test Procedure.pdf')).toBeVisible();
  await expect(page.getByText('1개 골랐습니다')).toBeVisible();
  await page.getByRole('button', { name: 'Box에서 그래프 만들기' }).click();
  await expect.poll(() => fake.box.built).toBe(1);
});

test('Box Drive is read only once the user connects it, and then on every start', async ({ page }) => {
  const fake = await fakeApi(page, { box: false });
  await page.goto('/manage/box');
  const drive = page.getByTestId('box-drive');
  await expect(drive.getByText('/Users/me/Library/CloudStorage/Box-Box')).toBeVisible();
  await expect(drive.getByRole('checkbox', { name: 'Plan.pdf' })).toHaveCount(0);  // nothing listed yet
  await drive.getByRole('button', { name: '연결', exact: true }).click();
  await expect(drive.getByRole('checkbox', { name: 'Plan.pdf' })).toBeVisible();
  await page.reload();
  await expect(page.getByTestId('box-drive').getByRole('checkbox', { name: 'Plan.pdf' })).toBeVisible();
  expect(fake.connected).toMatchObject({ box: true, google: false, onedrive: false, dropbox: false });
});

test('Box Drive is browsed like a folder: double-click opens, only documents can be checked', async ({ page }) => {
  await fakeApi(page, { box: false });
  await page.goto('/manage/box');
  const drive = page.getByTestId('box-drive');
  await drive.getByRole('button', { name: '연결', exact: true }).click();
  await expect(drive.getByRole('checkbox', { name: 'notes.txt' })).toBeDisabled();
  await expect(drive.getByRole('row', { name: /Plan\.pdf/ })).toContainText('2.4 MB');
  await drive.getByRole('row', { name: /Quality/ }).dblclick();
  await expect(drive.getByText('Audit.docx')).toBeVisible();
  // Going back is always the first row of the listing, with Select all right under it.
  const up = drive.getByRole('table').getByRole('button', { name: '뒤로' });
  const all = drive.getByRole('checkbox', { name: '모두 선택' });
  expect((await up.boundingBox())!.y).toBeLessThan((await all.boundingBox())!.y);
  await up.click();
  await expect(drive.getByText('Plan.pdf')).toBeVisible();
  await expect(drive.getByRole('button', { name: '뒤로' })).toBeDisabled();  // at the top already
});

test('Box Drive on this machine is found, browsed and built from', async ({ page }) => {
  const fake = await fakeApi(page, { box: false });
  await page.goto('/manage/box');
  const drive = page.getByTestId('box-drive');
  await drive.getByRole('button', { name: '연결', exact: true }).click();
  await drive.getByRole('row', { name: /Quality/ }).dblclick();
  await drive.getByRole('checkbox', { name: 'Audit.docx' }).check();
  await drive.getByRole('button', { name: 'Box-Box' }).click();
  await drive.getByRole('checkbox', { name: 'Plan.pdf' }).check();
  await drive.getByRole('button', { name: 'Box Drive에서 그래프 만들기' }).click();
  await expect.poll(() => fake.boxDrive).toEqual([[
    '/Users/me/Library/CloudStorage/Box-Box/Quality/Audit.docx',
    '/Users/me/Library/CloudStorage/Box-Box/Plan.pdf']]);
});

test('everything in a Box Drive folder is checked at once', async ({ page }) => {
  const fake = await fakeApi(page, { box: false });
  await page.goto('/manage/box');
  const drive = page.getByTestId('box-drive');
  await drive.getByRole('button', { name: '연결', exact: true }).click();
  const all = drive.getByRole('checkbox', { name: '모두 선택' });
  await all.check();
  await expect(drive.getByRole('checkbox', { name: 'Quality' })).toBeChecked();
  await expect(drive.getByRole('checkbox', { name: 'Plan.pdf' })).toBeChecked();
  await drive.getByRole('checkbox', { name: 'Plan.pdf' }).uncheck();
  await expect(all).not.toBeChecked();
  await all.check();
  await drive.getByRole('button', { name: 'Box Drive에서 그래프 만들기' }).click();
  await expect.poll(() => fake.boxDrive).toEqual([[
    '/Users/me/Library/CloudStorage/Box-Box/Quality', '/Users/me/Library/CloudStorage/Box-Box/Plan.pdf']]);
});

test('everything in a Box folder is picked at once', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto('/manage/box');
  const listed = page.getByTestId('box-api');
  await listed.getByRole('checkbox', { name: '모두 선택' }).check();
  await expect.poll(() => fake.box.picked).toEqual([
    { type: 'folder', id: '10', name: 'Specs' }, { type: 'file', id: 'f1', name: 'Leak Test Procedure.pdf' }]);
});

test('Box without an app says how to make one, with the address to register', async ({ page }) => {
  await fakeApi(page, { box: false });
  await page.goto('/manage/box');
  await expect(page.getByText('/v1/cloud/box/callback')).toBeVisible();
  await expect(page.locator('p').getByRole('link', { name: '키와 모델' })).toBeVisible();
});

test('the samples are offered only by a server that has them', async ({ page }) => {
  await fakeApi(page, { empty: true, samples: false });
  await page.goto('/');
  await expect(page.getByText('문서 폴더를 끌어다 놓으세요')).toBeVisible();
  await expect(page.getByRole('button', { name: '폴더 선택' })).toBeVisible();
  await expect(page.getByRole('button', { name: '샘플 문서로 체험' })).toHaveCount(0);
});

const BUILD = { id: 'b1', kind: 'build', state: 'reading', done: 1, total: 3, source: '', failed: [], documents: 0,
  known: 0, carried: 0, links: 0, skipped: 0, embedded: 0, error: null };

test('the build under way is the newest build job, and its cancel names it', async ({ page }) => {
  const fake = await fakeApi(page, { jobs: [
    { id: 'd1', kind: 'dump', state: 'done', message: '4 KB', documents: 3, finished_at: 1767225600, dump_ready: true },
    BUILD,
    { ...BUILD, id: 'b0', state: 'done' },
  ] });
  await page.goto('/manage');
  await page.getByRole('button', { name: '취소' }).click();
  await expect.poll(() => fake.cancelled).toEqual(['b1']);
});

test('a finished build says how many went in and why each failure failed, beside its name', async ({ page }) => {
  await fakeApi(page, { jobs: [{ ...BUILD, state: 'done', done: 3, total: 3, documents: 3, known: 1, elapsed: 125,
    failed: ['Sealed Budget.xlsx: the file is locked by a password or rights protection -- open it in Office, remove the protection, and add it again',
      'Archive: the folder did not list in time -- not read'] }] });
  await page.goto('/manage');
  await expect(page.getByText('성공 3 · 실패 2')).toBeVisible();
  await page.getByRole('button', { name: '결과 보기' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByText('이미 있음 1')).toBeVisible();
  const row = dialog.getByRole('row', { name: /Sealed Budget\.xlsx/ });
  await expect(row.getByRole('cell').nth(0)).toHaveText('Sealed Budget.xlsx');
  await expect(row.getByRole('cell').nth(1)).toHaveText('암호나 권한으로 보호된 파일입니다 — Office에서 보호를 풀고 다시 넣어 주세요');
  await expect(dialog.getByRole('row', { name: /Archive/ }).getByRole('cell').nth(1)).toHaveText('폴더 목록을 제때 받지 못해 읽지 않았습니다');
});

test('a build under way shows no result of the build before it', async ({ page }) => {
  await fakeApi(page, { jobs: [BUILD] });
  await page.goto('/manage');
  await expect(page.getByRole('button', { name: '취소' })).toBeVisible();
  await expect(page.getByRole('button', { name: '결과 보기' })).toHaveCount(0);
});

test('a build under way says how far its reading is', async ({ page }) => {
  await fakeApi(page, { jobs: [{ ...BUILD, percent: 42 }] });
  await page.goto('/manage');
  await expect(page.getByText('그래프 만드는 중 42%')).toBeVisible();
});

test('a build looking through folders says how many documents it has found', async ({ page }) => {
  await fakeApi(page, { jobs: [{ ...BUILD, done: 0, total: 0, looked: 120 }] });
  await page.goto('/manage');
  await expect(page.getByText('폴더를 살펴보는 중 · 문서 120개 찾음').first()).toBeVisible();
});

test('a document being read says how far, and which stage', async ({ page }) => {
  await fakeApi(page, { progress: { stage: 'outline', done: 12, total: 40, percent: 63 } });
  await page.goto('/manage/docs/f1?demo=1');
  await expect(page.getByText('읽는 중 · 63% — 개요 12/40')).toBeVisible();
});

test('a build and a reading say how long they have taken', async ({ page }) => {
  await fakeApi(page, { jobs: [{ ...BUILD, percent: 42, elapsed: 125 }],
    progress: { stage: 'outline', done: 12, total: 40, percent: 63 }, elapsed: 65 });
  await page.goto('/manage/docs/f1?demo=1');
  await expect(page.getByText('그래프 만드는 중 42% · 2분 5초')).toBeVisible();
  await expect(page.getByText('읽는 중 · 63% — 개요 12/40 · 1분 5초')).toBeVisible();
});

test('a build under way says how long its reading is expected to take still', async ({ page }) => {
  await fakeApi(page, { jobs: [{ ...BUILD, percent: 12, elapsed: 600, remaining: 98_000 }] });
  await page.goto('/manage');
  await expect(page.getByText('그래프 만드는 중 12% · 약 1일 3시간 남음')).toBeVisible();
  await expect(page.getByText('10분 0초 · 약 1일 3시간 남음', { exact: true })).toBeVisible();
});

test('a build still finding documents says the time left as at least', async ({ page }) => {
  await fakeApi(page, { jobs: [{ ...BUILD, percent: null, looked: 900, done: 10, total: 900, elapsed: 300, remaining: 5_400 }] });
  await page.goto('/manage');
  await expect(page.getByText('최소 약 1시간 30분 남음').first()).toBeVisible();
});

test('a page whose original is gone says so instead of a broken picture', async ({ page }) => {
  await fakeApi(page, { gone: true });
  await page.goto('/manage/docs/f1?demo=1');
  await expect(page.getByText('원본 파일을 찾을 수 없습니다')).toBeVisible();
});

test('a document of many pages stays inside a narrow window', async ({ page }) => {
  await page.setViewportSize({ width: 960, height: 900 });
  await fakeApi(page, { pageCount: 40 });
  await page.goto('/manage/docs/f1?demo=1');
  const frame = page.getByRole('img', { name: '1쪽' }).locator('xpath=ancestor::div[contains(@class,"rounded-lg")][1]');
  await expect(frame).toBeVisible();
  const box = (await frame.boundingBox())!;
  expect(box.x + box.width).toBeLessThanOrEqual(960);
});

test('a document read says how long its reading took', async ({ page }) => {
  await fakeApi(page, { elapsed: 3725 });
  await page.goto('/manage/docs/f1?demo=1');
  await expect(page.getByText('읽기 완료 · 1시간 2분 5초')).toBeVisible();
});

test('a finished dump is fetched from its own job', async ({ page }) => {
  await fakeApi(page, { jobs: [
    { id: 'd1', kind: 'dump', state: 'done', message: '4 KB', documents: 3, finished_at: 1767225600, dump_ready: true },
  ] });
  await page.goto('/manage/export');
  await expect(page.getByRole('link', { name: /neo4j\.dump 받기/ })).toHaveAttribute('href', '/v1/jobs/d1/file');
});

test('a server with a key asks for it, says when it is wrong, and is then asked with it', async ({ page }) => {
  const fake = await fakeApi(page, { key: 'k-invented' });
  await page.goto('/manage');
  const gate = page.getByRole('dialog', { name: 'API 키' });
  await expect(gate).toContainText('이 서버는 키를 요구합니다');
  await gate.getByLabel('서버 API 키').fill('k-wrong');
  await gate.getByRole('button', { name: '열기' }).click();
  await expect(gate).toContainText('키가 맞지 않습니다');
  await gate.getByLabel('서버 API 키').fill('k-invented');
  await gate.getByRole('button', { name: '열기' }).click();
  await expect(page.getByRole('link', { name: /PROC-2_가상 절차서/ })).toBeVisible();
  await expect(gate).toHaveCount(0);
  const cookie = (await page.context().cookies()).find((c) => c.name === 'graphme_key');
  expect([cookie?.value, cookie?.sameSite, cookie?.expires]).toEqual(['k-invented', 'Strict', -1]);
  expect(fake.refused).toBeGreaterThan(0);
});

test('the files a question found are picked by file, by hop or all, and downloaded in one zip', async ({ page }) => {
  await fakeApi(page);
  await page.goto('/?q=%EC%8B%9C%ED%97%98%20%EC%95%95%EB%A0%A5%EC%9D%80%3F');
  await page.getByRole('button', { name: '받기' }).click();
  const dialog = page.getByRole('dialog');
  const link = dialog.getByRole('link', { name: /선택한 \d+개 받기/ });
  const docsIn = async () => new URL((await link.getAttribute('href'))!, 'http://x').searchParams.getAll('doc');

  // All picked to begin with, each in its hop's folder.
  await expect(link).toHaveText('선택한 3개 받기');
  expect(await docsIn()).toEqual(['proc', 'spec', 'deck']);
  const folders = new URL((await link.getAttribute('href'))!, 'http://x').searchParams.getAll('folder');
  expect(folders).toEqual(['1차 - 질문으로 찾은 문서', '2차 - 연결된 문서', '3차 - 더 연결된 문서']);

  // A hop at a time.
  await dialog.getByRole('checkbox', { name: '2차 - 연결된 문서' }).uncheck();
  expect(await docsIn()).toEqual(['proc', 'deck']);
  // One file.
  await dialog.getByRole('checkbox', { name: '가상 보고.pptx' }).uncheck();
  expect(await docsIn()).toEqual(['proc']);
  // All, off and on.
  await dialog.getByRole('button', { name: '모두 해제' }).click();
  await expect(dialog.getByRole('button', { name: '선택한 0개 받기' })).toBeDisabled();
  await dialog.getByRole('button', { name: '모두 선택' }).click();
  expect(await docsIn()).toEqual(['proc', 'spec', 'deck']);
});

test.describe('on a Korean browser', () => {
  test.use({ locale: 'ko-KR' });

  test('the app speaks English until Korean is chosen', async ({ page }) => {
    await page.addInitScript(() => localStorage.removeItem('lang'));
    await fakeApi(page, { empty: true });
    await page.goto('/');
    await expect(page.getByText('Drop a folder of documents')).toBeVisible();
  });
});

test('Google Drive for desktop is connected once, then browsed and built from', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto('/manage/drive');
  const drive = page.getByTestId('google-drive');
  await expect(drive.getByText('/Users/me/Library/CloudStorage/GoogleDrive-me@invented.test')).toBeVisible();
  await drive.getByRole('button', { name: '연결', exact: true }).click();
  await drive.getByRole('checkbox', { name: 'Plan.pdf' }).check();
  await drive.getByRole('button', { name: 'Google Drive에서 그래프 만들기' }).click();
  await expect.poll(() => fake.boxDrive).toEqual([['/Users/me/Library/CloudStorage/GoogleDrive-me@invented.test/Plan.pdf']]);
  expect(fake.connected).toMatchObject({ box: false, google: true, onedrive: false, dropbox: false });
  await drive.getByRole('button', { name: '연결 해제' }).click();
  await expect(drive.getByRole('button', { name: '연결', exact: true })).toBeVisible();
});

test('without the drive\'s desktop app the page links to its install page, then finds it', async ({ page }) => {
  const fake = await fakeApi(page, { googleDrive: false });
  await page.goto('/manage/drive');
  const drive = page.getByTestId('google-drive');
  await expect(drive.getByRole('link', { name: 'Google Drive 설치하기' }))
    .toHaveAttribute('href', 'https://www.google.com/drive/download/');
  fake.found.google = true;  // installed meanwhile
  await drive.getByRole('button', { name: '설치했으면 다시 확인' }).click();
  await expect(drive.getByRole('button', { name: '연결', exact: true })).toBeVisible();
});

test('without Box Drive the Box page links to Box\'s downloads', async ({ page }) => {
  await fakeApi(page, { boxDrive: false });
  await page.goto('/manage/box');
  await expect(page.getByTestId('box-drive').getByRole('link', { name: 'Box Drive 설치하기' }))
    .toHaveAttribute('href', 'https://www.box.com/resources/downloads');
});

test('a file read and waiting for its turn in the build is not shown as left out', async ({ page }) => {
  await fakeApi(page, {
    jobs: [{ id: 'b', kind: 'build', state: 'reading', done: 1, total: 2, source: 'Google Drive', failed: [] }],
    reading: [{ name: '가상 점검표.pdf', format: 'pdf', in_space: false, document_id: null, file_id: 'f1',
      state: 'queued', modified: 1767225600 }],
  });
  await page.goto('/manage');
  const row = page.getByRole('link', { name: /가상 점검표/ }).locator('..');
  await expect(row.getByText('추가 대기')).toBeVisible();
  await expect(row.getByText('그래프 밖', { exact: true })).toHaveCount(0);
  await expect(row.getByRole('button', { name: '다시 읽기' })).toHaveCount(0); // nothing to redo
});

test('while a build runs the Drive page says so and does not start another', async ({ page }) => {
  const fake = await fakeApi(page, {
    jobs: [{ id: 'b', kind: 'build', state: 'reading', done: 1, total: 2, source: 'Google Drive', failed: [] }],
  });
  fake.connected.google = true;
  await page.goto('/manage/drive');
  await expect(page.getByRole('button', { name: 'Google Drive에서 그래프 만들기' })).toBeDisabled();
  await expect(page.getByText('그래프를 만드는 중입니다', { exact: false })).toBeVisible();
});

test('the workspace open is named in the top bar; another is opened, made and renamed there', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto('/manage');
  const menu = page.getByRole('button', { name: /워크스페이스: Default/ });
  await menu.click();
  await page.getByRole('menuitemradio', { name: 'Invented audits' }).click();
  await expect(page.getByRole('button', { name: /워크스페이스: Invented audits/ })).toBeVisible();
  expect(fake.opened).toEqual(['w2']);

  await page.getByRole('button', { name: /워크스페이스: Invented audits/ }).click();
  await page.getByRole('menuitem', { name: '새 워크스페이스' }).click();
  await page.getByRole('dialog').getByRole('textbox').fill('Invented project');
  await page.getByRole('dialog').getByRole('button', { name: '만들기' }).click();
  await expect(page.getByRole('button', { name: /워크스페이스: Invented project/ })).toBeVisible();
  expect(fake.opened).toEqual(['w2', 'w3']);  // made, then opened

  await page.getByRole('button', { name: /워크스페이스: Invented project/ }).click();
  await page.getByRole('menuitem', { name: '이름 바꾸기' }).click();
  await expect(page.getByRole('dialog').getByRole('textbox')).toHaveValue('Invented project');
  await page.getByRole('dialog').getByRole('textbox').fill('Invented pilot');
  await page.getByRole('dialog').getByRole('button', { name: '저장' }).click();
  await expect(page.getByRole('button', { name: /워크스페이스: Invented pilot/ })).toBeVisible();
});

test('a workspace is deleted only once its name is typed, and never the one open', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto('/manage/danger');
  const section = page.getByTestId('delete-workspace');
  await expect(section.getByRole('combobox')).not.toContainText('Default');  // the one open
  const remove = section.getByRole('button', { name: '워크스페이스 삭제' });
  await expect(remove).toBeDisabled();
  await section.getByRole('textbox').fill('Invented audit');
  await expect(remove).toBeDisabled();
  await section.getByRole('textbox').fill('Invented audits');
  await remove.click();
  await expect.poll(() => fake.deletedWorkspaces).toEqual(['w2']);
});

test('a server with its own graph DB shows no workspaces', async ({ page }) => {
  await fakeApi(page, { workspaces: false });
  await page.goto('/manage/danger');
  await expect(page.getByRole('button', { name: /워크스페이스:/ })).toHaveCount(0);
  await expect(page.getByTestId('delete-workspace')).toHaveCount(0);
});

test('OneDrive and its SharePoint libraries are connected once, browsed and built from', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto('/manage');
  // One Drives entry in the side menu, a tab per drive inside it.
  await page.getByRole('navigation', { name: '관리' }).getByRole('link', { name: '드라이브' }).click();
  await page.getByRole('link', { name: 'OneDrive/SharePoint' }).click();
  await expect(page.getByText('SharePoint 라이브러리는', { exact: false })).toBeVisible();  // how to sync one
  const drive = page.getByTestId('onedrive-drive');
  await drive.getByRole('button', { name: '연결', exact: true }).click();
  await drive.getByRole('checkbox', { name: 'Plan.pdf' }).check();
  await drive.getByRole('button', { name: 'OneDrive에서 그래프 만들기' }).click();
  await expect.poll(() => fake.boxDrive).toEqual([['/Users/me/Library/CloudStorage/CloudStorage/Plan.pdf']]);
  expect(fake.connected.onedrive).toBe(true);
});

test('without OneDrive the page links to its download', async ({ page }) => {
  await fakeApi(page, { oneDrive: false });
  await page.goto('/manage/onedrive');
  await expect(page.getByTestId('onedrive-drive').getByRole('link', { name: 'OneDrive 설치하기' }))
    .toHaveAttribute('href', 'https://www.microsoft.com/microsoft-365/onedrive/download');
});

test('Dropbox, iCloud Drive and Synology Drive share one page: a found one is built from', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto('/manage/drive');
  await page.getByRole('link', { name: '다른 드라이브' }).click();
  await expect(page.getByTestId('icloud-drive').getByRole('link', { name: 'iCloud Drive 설치하기' })).toBeVisible();
  await expect(page.getByTestId('synology-drive').getByRole('link', { name: 'Synology Drive 설치하기' })).toBeVisible();
  const drive = page.getByTestId('dropbox-drive');
  await drive.getByRole('button', { name: '연결', exact: true }).click();
  await drive.getByRole('checkbox', { name: 'Plan.pdf' }).check();
  await drive.getByRole('button', { name: 'Dropbox에서 그래프 만들기' }).click();
  await expect.poll(() => fake.boxDrive).toEqual([['/Users/me/Library/CloudStorage/Dropbox/Plan.pdf']]);
  expect(fake.connected).toMatchObject({ dropbox: true, icloud: false, synology: false });
});

test('a connected drive says how much of it is kept on this computer', async ({ page }) => {
  await fakeApi(page);
  await page.goto('/manage/box');
  const drive = page.getByTestId('box-drive');
  await drive.getByRole('button', { name: '연결', exact: true }).click();
  await expect(drive.getByText('이 컴퓨터에서 차지하는 용량 · 991.9 MB (파일 102개)')).toBeVisible();
  await expect(drive.getByText('빌드가 읽은 온라인 전용 파일은', { exact: false })).toBeVisible();
});

test('a folder picked is uploaded, its documents only, and built into the graph', async ({ page }) => {
  const fake = await fakeApi(page, { empty: true });
  const folder = test.info().outputPath('Invented folder');
  for (const [name, text] of [['Valve Spec.docx', 'x'], ['Sub/Leak Test.pdf', 'x'], ['notes.txt', 'x'],
    ['~$Valve Spec.docx', 'lock'], ['.hidden/Old.pdf', 'x']]) {
    fs.mkdirSync(path.dirname(path.join(folder, name)), { recursive: true });
    fs.writeFileSync(path.join(folder, name), text);
  }
  await page.goto('/');
  await page.locator('input[type=file]').first().setInputFiles(folder);
  await expect(page.getByText('2개 올림 · 3개 건너뜀')).toBeVisible();
  expect(fake.uploaded.sort()).toEqual(['Leak Test.pdf', 'Valve Spec.docx']);
  await expect.poll(() => fake.built).toEqual([['up1', 'up2']]); // asked once the toast is up
});

test('a folder dropped on the page is uploaded and built the same way', async ({ page }) => {
  const fake = await fakeApi(page, { empty: true });
  await page.goto('/');
  const dropped = await page.evaluateHandle(() => {
    const data = new DataTransfer();
    for (const name of ['Valve Spec.docx', 'notes.txt']) data.items.add(new File(['x'], name));
    return data;
  });
  const box = page.getByText('문서 폴더를 끌어다 놓으세요');
  await box.dispatchEvent('dragover', { dataTransfer: dropped });
  await box.dispatchEvent('drop', { dataTransfer: dropped });
  await expect(page.getByText('1개 올림 · 1개 건너뜀')).toBeVisible();
  expect(fake.uploaded).toEqual(['Valve Spec.docx']);
  await expect.poll(() => fake.built).toEqual([['up1']]);
});

test('while the graph DB starts the page says so, and goes on once it answers', async ({ page }) => {
  const fake = await fakeApi(page, { starting: 1 });
  await page.goto('/');
  await expect(page.getByText('그래프 DB를 준비하는 중')).toBeVisible();
  await expect(page.getByText('그래프 DB를 준비하는 중')).toBeHidden({ timeout: 10_000 });
  expect(fake.starting).toBe(0);
  await expect(page.getByText('그래프 DB 준비 중…')).toBeHidden();
});

test('what keeps the server from running is listed on the settings page until it is put right', async ({ page }) => {
  await fakeApi(page, { problems: ['The LLM API key is empty', 'The viewer bundle is missing'] });
  await page.goto('/');
  await expect(page.getByRole('alert')).toContainText('The LLM API key is empty (+1)');
  await page.getByRole('link', { name: '설정 열기' }).click();
  const listed = page.getByRole('list', { name: '준비 안 됨' });
  await expect(listed.getByRole('listitem')).toHaveText(['The LLM API key is empty', 'The viewer bundle is missing']);
  await expect(page.getByRole('alert')).toHaveCount(0); // not said twice on the page that puts it right
  await page.getByLabel('OpenAI API 키').fill('sk-test-abcd');
  await page.getByRole('button', { name: '저장' }).click();
  await expect(page.getByText('준비됐습니다')).toBeVisible();
  await expect(listed).toHaveCount(0);
});

test('MCP and the workspace changed outside the page are shown without reopening it', async ({ page }) => {
  // The icon's menu turned MCP off and the switch stayed on; a workspace opened by an MCP client
  // left the top bar naming the old one.
  const fake = await fakeApi(page);
  await page.goto('/manage/settings');
  const allowed = page.getByRole('checkbox', { name: /MCP 사용/ });
  await expect(allowed).toBeChecked();
  fake.workspaces.mcp_enabled = false;
  fake.workspaces.active = 'w2';
  await expect(allowed).not.toBeChecked({ timeout: 8000 });
  await expect(page.getByRole('button', { name: /워크스페이스: Invented audits/ })).toBeVisible();
});

test('a document opens its original in the app this computer opens it with', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto('/manage/docs/spec');
  await page.getByRole('button', { name: '원본 열기' }).click();
  await expect.poll(() => fake.originals).toEqual(['spec']);
});

// Mail --------------------------------------------------------------------------------------

const english = async (page: import('@playwright/test').Page) =>
  page.addInitScript(() => localStorage.setItem('lang', 'en'));

/** The account Thunderbird keeps, connected: how a mailbox is connected in the public app. */
async function connectMailbox(page: import('@playwright/test').Page, fake: Awaited<ReturnType<typeof fakeApi>>) {
  fake.mail.thunderbird.installed = true;
  fake.mail.thunderbird.accounts = [{ directory: '/invented/ImapMail/imap.gmail.com', address: 'kim@invented.test', connected: false }];
  await page.goto('/manage/mail');
  await page.getByRole('region', { name: 'Connect Gmail and Outlook with Thunderbird' }).getByRole('button', { name: 'Connect' }).click();
}


test('Gmail connects through Thunderbird: installed, opened to add the account, then connected', async ({ page }) => {
  await english(page);
  const fake = await fakeApi(page);
  await page.goto('/manage/mail');
  await expect(page.getByRole('heading', { name: 'Connect Gmail and Outlook with Thunderbird' })).toBeVisible();
  await expect(page.getByRole('button', { name: /Sign in with (Google|Microsoft)/ })).toHaveCount(0);
  await page.getByRole('button', { name: /Install Thunderbird/ }).click();
  await page.getByRole('button', { name: 'Add a mail account in Thunderbird' }).click();
  expect(fake.mail.thunderbird.opened).toBe(1);
  // The account Thunderbird signed in to shows up by itself; connecting it counts it.
  const box = page.getByRole('region', { name: 'Connect Gmail and Outlook with Thunderbird' });
  await box.getByRole('button', { name: 'Connect' }).click();
  await expect(page.getByTestId('mail-question')).toHaveText('1,240 messages since 2021-03 · 96 attachments (38 MB)');
  await expect(box.getByText('Connected')).toBeVisible();
  await expect(box.getByText(/Type your address in the Thunderbird window/)).toHaveCount(0);
});

test('an install that fails says so in the page words, and can be asked again', async ({ page }) => {
  await english(page);
  const fake = await fakeApi(page);
  fake.mail.thunderbird.error = "Thunderbird's installer ended without installing it";
  await page.goto('/manage/mail');
  await expect(page.getByText('Thunderbird was not installed. Press the button to try again.')).toBeVisible();
  await expect(page.getByRole('button', { name: /Install Thunderbird/ })).toBeVisible();
});

test('with mail connected, starting at login is offered once and Thunderbird closed is said', async ({ page }) => {
  await english(page);
  const fake = await fakeApi(page);
  fake.mail.thunderbird.running = false;
  await connectMailbox(page, fake);
  await expect(page.getByText('Thunderbird is closed, so no new mail is coming in.')).toBeVisible();
  await page.getByRole('button', { name: 'Start Thunderbird' }).click();
  await expect(page.getByText('Thunderbird is closed, so no new mail is coming in.')).toHaveCount(0);
  await expect(page.getByText(/Type your address in the Thunderbird window/)).toHaveCount(0);
  await page.getByRole('button', { name: 'Start with the computer' }).click();
  expect(fake.mail.login).toEqual([true]);
  await expect(page.getByRole('button', { name: 'Start with the computer' })).toHaveCount(0);
});

test('only the last months reads from that date and offers the earlier mail later', async ({ page }) => {
  await english(page);
  const fake = await fakeApi(page);
  await connectMailbox(page, fake);
  await page.getByLabel('Months').fill('6');
  await page.getByRole('button', { name: 'Only the last 6 months' }).click();
  await expect.poll(() => fake.mail.read.length).toBe(1);
  const since = new Date(); since.setUTCMonth(since.getUTCMonth() - 6);
  expect(fake.mail.read[0]).toBe(since.toISOString().slice(0, 10));
  await page.getByRole('button', { name: 'Read earlier mail' }).click();
  await expect.poll(() => fake.mail.earlier).toBe(1);
});


test('a mail workspace shows no folder, drive or upload entries', async ({ page }) => {
  await english(page);
  await fakeApi(page, { mailWorkspace: true });
  await page.goto('/manage');
  const nav = page.getByRole('navigation', { name: 'Manage' });
  await expect(nav.getByRole('link', { name: 'Mail' })).toBeVisible();
  for (const name of ['Drives', 'Box', 'Google Drive', 'OneDrive/SharePoint', 'Other drives']) await expect(nav.getByRole('link', { name })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Add folder' })).toHaveCount(0);
});

test('a document deleted from its page is not asked for again', async ({ page }) => {
  await english(page);
  const fake = await fakeApi(page);
  await page.goto('/manage/docs/spec');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  const after: string[] = [];
  page.on('request', (r) => {
    if (fake.deletedDocs.length && new URL(r.url()).pathname.startsWith('/v1/documents/spec')) after.push(r.url());
  });
  await page.getByRole('button', { name: 'Delete document' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Delete document' }).click();
  await expect(page).toHaveURL(/\/manage$/);
  await page.waitForTimeout(500);
  expect(fake.deletedDocs).toEqual(['spec']);
  expect(after).toEqual([]);
});

test('a mail workspace deletes and empties nothing from the app: its mailbox says what it holds', async ({ page }) => {
  await english(page);
  await fakeApi(page, { mailWorkspace: true });
  await page.goto('/manage/docs/spec');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Delete document' })).toHaveCount(0);
  await page.goto('/manage/danger');
  await expect(page.getByText('A mail workspace follows its mailbox')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Reset graph' })).toHaveCount(0);
});

test('a message found shows under its subject, and its preview is the message, not pages', async ({ page }) => {
  await english(page);
  await fakeApi(page, { mailDoc: true });
  await page.goto('/?q=valve%20order');
  const found = page.getByRole('treeitem').first();
  await expect(found).toContainText('Invented valve order');
  await expect(found).not.toContainText('emb0a1b2c3d');  // the digest is the program's, not the reader's
  await found.click();
  const preview = page.getByLabel('Preview');
  await expect(preview.getByTestId('mail-headers')).toContainText('lee@invented.test');
  await expect(preview.getByText('Please confirm the invented order.')).toBeVisible();
  await expect(preview.getByText('Cannot draw the pages')).toHaveCount(0);
});

test('a message opens with its headers, body and attachments', async ({ page }) => {
  await english(page);
  await fakeApi(page, { mailDoc: true });
  await page.goto('/manage/docs/msg');
  await expect(page.getByRole('heading', { name: 'Invented valve order' })).toBeVisible();
  const headers = page.getByTestId('mail-headers');
  await expect(headers).toContainText('Jan 5, 2026');  // when it was sent, as people read a date
  await expect(headers).toContainText('lee@invented.test');
  await expect(headers).toContainText('kim@invented.test');
  await expect(page.getByText('Please confirm the invented order.')).toBeVisible();
  // A document the body only names by number is not an attachment.
  await expect(page.getByRole('link', { name: /PROC-2/ })).toHaveCount(0);
  await page.getByRole('link', { name: /SPEC-1_가상 규격서/ }).click();
  await expect(page).toHaveURL(/\/manage\/docs\/spec/);
});

test('Cancel on the first question forgets the account and its empty workspace at once', async ({ page }) => {
  await english(page);
  const fake = await fakeApi(page);
  await connectMailbox(page, fake);
  await page.getByRole('button', { name: 'Cancel' }).click();
  await expect.poll(() => fake.mail.left).toEqual(['a1:delete']);
  await expect(page.getByTestId('mail-question')).toHaveCount(0);
});

test('disconnecting keeps the workspace at one click, and deletes it only once its address is typed', async ({ page }) => {
  await english(page);
  const fake = await fakeApi(page);
  await connectMailbox(page, fake);
  await page.getByRole('button', { name: 'Read all' }).click();
  await page.getByRole('button', { name: 'Disconnect' }).click();
  const del = page.getByRole('button', { name: 'Delete its workspace too' });
  await expect(del).toBeDisabled();
  await page.getByLabel(/Type kim@invented.test/).fill('kim@invented.test');
  await del.click();
  await expect.poll(() => fake.mail.left).toEqual(['a1:delete']);

  await connectMailbox(page, fake);
  await page.getByRole('button', { name: 'Read all' }).click();
  await page.getByRole('button', { name: 'Disconnect' }).click();
  await page.getByRole('button', { name: 'Keep its workspace' }).click();
  await expect.poll(() => fake.mail.left).toEqual(['a1:delete', 'a1:keep']);
});

test('Box is asked again only until its sign-in lands', async ({ page }) => {
  // The sign-in link was kept after it landed, so the page asked the server every two seconds for good.
  const fake = await fakeApi(page);
  fake.box.connected = false;
  await page.goto('/manage/box');
  await page.getByRole('button', { name: 'Box 연결' }).click();
  fake.box.connected = true;
  await expect(page.getByTestId('box-api')).toBeVisible();
  let asked = 0;
  page.on('request', (r) => { if (new URL(r.url()).pathname === '/v1/cloud/box') asked += 1; });
  await page.waitForTimeout(4500);
  expect(asked).toBe(0);
});

test('a drive says again how much it keeps once a build ends', async ({ page }) => {
  // The answer was kept under "not building": the build's end brought back the one from before it.
  const fake = await fakeApi(page, { jobs: [{ ...BUILD, id: 'bx', state: 'done', documents: 1 }] });
  fake.connected.box = true;
  let served = 0;
  await page.route('**/v1/drives/box/usage', (route) => { served += 1; return route.fulfill({ json: { bytes: served * 1e6, files: served } }); });
  await page.goto('/manage/box');
  const drive = page.getByTestId('box-drive');
  await expect(drive.getByText('(파일 1개)', { exact: false })).toBeVisible();
  await drive.getByRole('checkbox', { name: 'Plan.pdf' }).check();
  await drive.getByRole('button', { name: 'Box Drive에서 그래프 만들기' }).click();
  await expect(drive.getByRole('status')).toBeVisible();
  await expect(drive.getByRole('status')).toHaveCount(0);  // the build ended
  await expect(drive.getByText(`(파일 ${served}개)`, { exact: false })).toBeVisible();
  expect(served).toBeGreaterThan(1);
});

test('another workspace opened asks for the library once', async ({ page }) => {
  await fakeApi(page);
  await page.goto('/manage');
  await expect(page.getByText('가상 보고', { exact: false }).first()).toBeVisible();
  let asked = 0;
  page.on('request', (r) => { if (new URL(r.url()).pathname === '/v1/documents') asked += 1; });
  await page.getByRole('button', { name: /워크스페이스: Default/ }).click();
  await page.getByRole('menuitemradio', { name: 'Invented audits' }).click();
  await expect(page.getByRole('button', { name: /워크스페이스: Invented audits/ })).toBeVisible();
  await page.waitForTimeout(1500);
  expect(asked).toBe(1);
});

test('a drive that cannot be connected says why', async ({ page }) => {
  await fakeApi(page, { box: false });
  await page.route('**/v1/drives/box/connect', (route) => route.fulfill({ status: 409, json: { detail: 'Invented refusal' } }));
  await page.goto('/manage/box');
  const drive = page.getByTestId('box-drive');
  await drive.getByRole('button', { name: '연결', exact: true }).click();
  await expect(drive.getByText('Invented refusal')).toBeVisible();
});

test('a cancel the server refuses says why', async ({ page }) => {
  await fakeApi(page, { jobs: [BUILD] });
  await page.route('**/v1/jobs/b1/cancel', (route) => route.fulfill({ status: 409, json: { detail: 'Invented: already ending' } }));
  await page.goto('/manage');
  await page.getByRole('button', { name: '취소' }).click();
  await expect(page.getByText('Invented: already ending')).toBeVisible();
});

test('mail waiting for its closed workspace is said on the account', async ({ page }) => {
  await english(page);
  const fake = await fakeApi(page);
  fake.mail.accounts.push({ id: 'o1', kind: 'outlook', host: 'graph.microsoft.com', port: 443, address: 'lee@invented.test',
    workspace: 'm1', state: 'current', count: null, read_since: null, last_checked: null, error: null, waiting: 2 });
  await page.goto('/manage/mail');
  await expect(page.getByText('2 new messages are read in; they go into the graph when the lee@invented.test workspace is opened.')).toBeVisible();
});

test('a folder chosen to build daily is listed with its time, and the library says what waits', async ({ page }) => {
  await english(page);
  const fake = await fakeApi(page);
  fake.watch.push({ kind: 'mail', id: 'a1', workspace: 'm1', mode: 'manual', at: null, path: null, name: 'kim@invented.test',
    changed: 4, missing: [], next_build: null, building: false });
  fake.watchFolders.push({ path: '/Users/me/Invented minutes', kind: 'folder' }, { path: '/Users/me/Invented reports', kind: 'folder' });
  await page.goto('/manage/watch');
  await page.getByLabel('A folder built here').selectOption('/Users/me/Invented reports');
  await page.getByRole('button', { name: 'Add', exact: true }).click();
  await page.getByLabel('When: Invented reports').selectOption('daily');
  await expect(page.getByLabel('Build time: Invented reports')).toHaveValue('02:00');
  const row = page.getByTestId(`watch-${fake.watch[1].id as string}`);
  await expect(row.getByText('02:00')).toBeVisible();
  fake.watch[1].changed = 3;
  fake.watch[1].missing = [{ path: '/Users/me/Invented reports/old plan.docx', document_id: 'proc' }];
  await page.goto('/manage');
  // The mail account left manual is not watched: its mail held is not counted.
  await expect(page.getByTestId('watch-badge')).toHaveText('Watching · 3 changed · next 02:00');
  await page.getByTestId('watch-badge').click();
  await expect(page.getByText('1 missing')).toBeVisible();
  await page.getByRole('button', { name: 'Build now: kim@invented.test' }).click();
  await expect.poll(() => fake.watchBuilt).toEqual(['a1']);
});

test('a file gone from a watched folder is deleted from the graph only once confirmed', async ({ page }) => {
  await english(page);
  const fake = await fakeApi(page);
  fake.watch.push({ kind: 'folder', id: 'f1', workspace: 'default', mode: 'manual', at: null, path: '/Users/me/Invented reports',
    name: 'Invented reports', changed: 0, next_build: null, building: false, error: 'the folder is not there',
    missing: [{ path: '/Users/me/Invented reports/old plan.docx', document_id: 'proc' }] });
  await page.goto('/manage');
  await expect(page.getByTestId('watch-badge')).toHaveText('Watching · 0 changed · 1 cannot be read');
  await page.goto('/manage/watch');
  await expect(page.getByText('Its folder cannot be read, so nothing is built: the folder is not there')).toBeVisible();
  await page.getByText('1 missing').click();
  await page.getByTestId('watch-f1').getByRole('button', { name: 'Delete document' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByText('old plan.docx')).toBeVisible();
  expect(fake.deletedDocs).toEqual([]);  // asked first
  await dialog.getByRole('button', { name: 'Delete document' }).click();
  await expect.poll(() => fake.deletedDocs).toEqual(['proc']);
  await expect(page.getByText('1 missing')).toHaveCount(0);
});

test('the links map opens as a sky in 3D, and a flat map chosen stays chosen', async ({ page }) => {
  await fakeApi(page);
  await page.goto('/manage/map');
  const view = page.getByRole('group', { name: '보기' });
  await expect(view.getByRole('button', { name: '3d' })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('canvas')).toHaveCount(1);
  await expect(page.getByRole('button', { name: '회전' })).toHaveAttribute('aria-pressed', 'true');

  await view.getByRole('button', { name: '2d' }).click();
  await expect(page.getByRole('button', { name: '회전' })).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('group', { name: '보기' }).getByRole('button', { name: '2d' })).toHaveAttribute('aria-pressed', 'true');
});

test('the top bar opens the conversation, or a new one, in the small window', async ({ page }) => {
  const fake = await fakeApi(page);
  fake.threads.t9 = { id: 't9', title: '', scope: null, workspace: 'default', turns: [], created_at: 1, updated_at: 1 };
  await page.goto('/');
  await page.getByRole('button', { name: '작은 창으로 열기' }).click();
  await expect.poll(() => fake.minis).toEqual([{}]);
  await page.goto('/c/t9');
  await page.getByRole('button', { name: '작은 창으로 열기' }).click();
  await expect.poll(() => fake.minis).toEqual([{}, { thread: 't9' }]);
});

test('the small window begins a conversation in the workspace chosen in it', async ({ page }) => {
  const fake = await fakeApi(page);
  fake.threads.t9 = { id: 't9', title: '', scope: null, workspace: 'default', turns: [], created_at: 1, updated_at: 1 };
  await page.goto('/mini/t9');
  const choice = page.getByRole('combobox', { name: '이 워크스페이스에서 새 대화' });
  await expect(choice).toHaveValue('default');
  await choice.selectOption({ label: 'Invented audits' });
  await expect(page).toHaveURL(/\/mini\/t2$/);
  expect(fake.threads.t2.workspace).toBe('w2');
  await expect(choice).toHaveValue('w2');
});

test('the paperclip picks files to ask about, as a drop does', async ({ page }) => {
  const fake = await fakeApi(page);
  await page.goto(`/?q=${encodeURIComponent('시험 압력은?')}&k=5`);
  await expect(page).toHaveURL(/\/c\/t1$/);
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '파일 첨부 — 고른 파일이 질문 범위가 됩니다' }).click();
  await (await chooser).setFiles({ name: 'Invented memo.docx', mimeType: 'application/octet-stream', buffer: Buffer.from('x') });
  await expect.poll(() => fake.uploaded).toContain('Invented memo.docx');
});

test('the small window lists the conversations and opens one in itself', async ({ page }) => {
  const fake = await fakeApi(page);
  fake.threads.t8 = { id: 't8', title: '가상 이전 대화', scope: null, workspace: 'default', turns: [], created_at: 1, updated_at: 1 };
  fake.threads.t9 = { id: 't9', title: '', scope: null, workspace: 'default', turns: [], created_at: 1, updated_at: 2 };
  await page.goto('/mini/t9');
  await page.getByRole('button', { name: '대화' }).click();
  await page.getByRole('menuitem', { name: '가상 이전 대화' }).click();
  await expect(page).toHaveURL(/\/mini\/t8$/);
});

test('the conversations column folds away and comes back, as Claude lets it', async ({ page }) => {
  await fakeApi(page);
  await page.setViewportSize({ width: 1400, height: 900 });
  await page.goto(`/?q=${encodeURIComponent('시험 압력은?')}&k=5`);
  await expect(page).toHaveURL(/\/c\/t1$/);
  const column = page.getByRole('complementary', { name: '대화' });
  await expect(column).toBeVisible();
  await page.getByRole('button', { name: '대화 목록 숨기기' }).click();
  await expect(column).toHaveCount(0);
  await page.getByRole('button', { name: '대화', exact: true }).click();
  await expect(page.getByRole('menuitem', { name: '새 대화' })).toBeVisible();
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: '대화 목록 보기' }).click();
  await expect(column).toBeVisible();
});

test('the universe workspace is the default: marked so, asked when open, and another may be made default', async ({ page }) => {
  const fake = await fakeApi(page);
  Object.assign(fake.workspaces, { default: 'universe', universe: true });
  fake.threads.t9 = { id: 't9', title: '', scope: null, workspace: 'default', turns: [], created_at: 1, updated_at: 1 };
  await page.goto('/');
  const menu = page.getByRole('button', { name: '워크스페이스: Universe workspace (default)' });
  await expect(menu).toBeVisible();
  await menu.click();
  await page.getByRole('menuitemradio', { name: 'Invented audits' }).click();
  await expect(page.getByRole('button', { name: '워크스페이스: Invented audits' })).toBeVisible();
  await page.getByRole('button', { name: '워크스페이스: Invented audits' }).click();
  await page.getByRole('menuitem', { name: '앱을 열 때 이 워크스페이스로 시작' }).click();
  await expect(page.getByRole('button', { name: '워크스페이스: Invented audits (default)' })).toBeVisible();
  await page.goto('/mini/t9');
  await page.getByRole('combobox', { name: '이 워크스페이스에서 새 대화' }).selectOption({ label: 'Universe workspace' });
  await expect(page).toHaveURL(/\/mini\/t\d+$/);
  expect(Object.values(fake.threads).some((t) => t.workspace === 'universe')).toBe(true);
});

test('conversations are listed by workspace, the universe first, five each with the rest behind “…”', async ({ page }) => {
  const fake = await fakeApi(page);
  for (let i = 1; i <= 7; i++) fake.threads[`u${i}`] = { id: `u${i}`, title: `가상 전체 대화 ${i}`, scope: null, workspace: 'universe', turns: [], created_at: 1, updated_at: 100 - i };
  fake.threads.a1 = { id: 'a1', title: '가상 감사 대화', scope: null, workspace: 'w2', turns: [], created_at: 1, updated_at: 50 };
  await page.goto('/');
  const universe = page.getByRole('region', { name: 'Universe workspace' });
  const audits = page.getByRole('region', { name: 'Invented audits' });
  await expect(universe.getByRole('link')).toHaveCount(5);
  await expect(audits.getByRole('link', { name: '가상 감사 대화' })).toBeVisible();
  await universe.getByRole('button', { name: '… 2개 더' }).click();
  await page.getByRole('menuitem', { name: '가상 전체 대화 7' }).click();
  await expect(page).toHaveURL(/\/c\/u7$/);
  // The small window's menu: the same groups, the rest shown in place.
  await page.goto('/mini/a1');
  await page.getByRole('button', { name: '대화', exact: true }).click();
  const group = page.getByRole('group', { name: 'Universe workspace' });
  await expect(group.getByRole('menuitem')).toHaveCount(6);
  await group.getByRole('menuitem', { name: '… 2개 더' }).click();
  await page.getByRole('menuitem', { name: '가상 전체 대화 6' }).click();
  await expect(page).toHaveURL(/\/mini\/u6$/);
});

test('a conversation asking another workspace names its documents from that workspace', async ({ page }) => {
  const fake = await fakeApi(page);
  fake.threads.t9 = { id: 't9', title: '감사 질문', scope: ['audit'], workspace: 'w2', turns: [], created_at: 1, updated_at: 1 };
  await page.goto('/c/t9');
  await expect(page.getByRole('group', { name: '질문 범위' })).toContainText('가상 감사 보고서');
});

test('the home page says every workspace is searched while the universe is open', async ({ page }) => {
  const fake = await fakeApi(page);
  Object.assign(fake.workspaces, { default: 'universe', universe: true });
  await page.goto('/');
  await expect(page.getByText('모든 워크스페이스(2개)에서 찾습니다', { exact: false })).toBeVisible();
});

test('the universe manages every workspace: the library and the map hold each one\'s documents', async ({ page }) => {
  const fake = await fakeApi(page);
  Object.assign(fake.workspaces, { default: 'universe', universe: true });
  await page.goto('/manage');
  const audit = page.getByRole('listitem').filter({ hasText: '가상 감사 보고서' });
  await expect(audit.getByTestId('row-workspace')).toHaveText('Invented audits');
  // Another workspace's document opens read from it, not from the one open.
  await expect(audit.getByRole('link').first()).toHaveAttribute('href', '/manage/docs/audit?workspace=w2');
  await page.goto('/manage/map');
  await expect(page.getByText('문서 4개 · 연결 1개')).toBeVisible();
});

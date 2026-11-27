(() => {
  const analysis = $('analysisCard');
  const panel = el('section', undefined, 'card');
  panel.hidden = true;
  analysis.after(panel);
  const launcher = el('button', 'Investigate this change', 'secondary');
  launcher.type = 'button';
  launcher.hidden = true;
  analysis.append(launcher);
  let question, record, project;
  const root = '/api/analysis/investigations/';
  const actor = () => $('actor').value;
  const post = (url, data) => api(url, {method:'POST', body:JSON.stringify(data)});
  const display = value => value === null || value === undefined ? 'Unavailable' : String(value);
  const titles = {
    define: 'What happened?', noise_pause: 'Is the change outside normal variation?',
    decompose: 'What contributes to the change?', locate: 'Where and when?',
    data_quality: 'Rule out data issues', context: 'Tell me what you know',
    hypotheses: 'Test possible reasons', present: 'Review the evidence', completed: 'What we can and cannot say',
    blocked: 'Verification blocked this investigation', quality_blocked: 'Source review needed'
  };

  function details(label, data) {
    const wrapper = el('details');
    wrapper.append(el('summary', label), el('pre', JSON.stringify(data, null, 2)));
    panel.append(wrapper);
  }
  function control(label, type, values = [], container = panel) {
    const wrap = el('label', label);
    const field = el(type === 'select' ? 'select' : 'input');
    if (type !== 'select') field.type = type;
    for (const [value, labelText] of values) {
      const item = el('option', labelText);
      item.value = value;
      field.append(item);
    }
    wrap.append(field);
    container.append(wrap);
    return field;
  }
  function action(label, fn, container = panel) {
    const button = el('button', label);
    button.type = 'button';
    button.onclick = async () => {
      button.disabled = true;
      try {
        await fn();
      } catch (error) {
        container.append(el('p', error.message, 'subtle'));
      } finally {
        button.disabled = false;
      }
    };
    container.append(button);
    return button;
  }
  function step(acknowledge = false, override = false) {
    return async () => {
      record = await post(root + record.id + '/steps', {actor:actor(), step:record.stage, acknowledge, override});
      render();
    };
  }
  function info(text) {
    panel.append(el('p', text));
  }
  function grid(header, rows) {
    const host = el('div', undefined, 'scroll');
    panel.append(host);
    table(host, header, rows);
  }
  function compare() {
    const comparison = record.comparison;
    info(comparison.metric + ' · ' + comparison.timezone);
    comparison.periods.forEach(p => info(p.label + ' · ' + p.start + ' through ' + p.end + ' (end excluded)'));
    const problem = record.step_results.define;
    if (problem?.change != null) {
      grid(['Baseline', 'Current', 'Change', 'Change %'], [[problem.before, problem.after, problem.change, display(problem.change_pct)]]);
      const rule = problem.noise;
      if (rule.method) info(rule.method);
      if ('statistic' in rule) {
        const test = rule.seasonally_adjusted_welch || rule;
        info(test.statistic == null ? test.reason : 't = ' + test.statistic + ' · two-sided p = ' + test.p_value_two_sided);
        if (rule.seasonally_adjusted_welch) info('Verdict uses the reviewer-selected prior-cycle adjustment.');
        const days = rule.zero_filled_days;
        if (days.baseline.length || days.current.length) {
          info('Days with no rows entered as zero. Baseline: ' + (days.baseline.join(', ') || 'none')
            + ' · Current: ' + (days.current.join(', ') || 'none'));
        }
      }
      info(rule.verdict === 'within_normal_variation'
        ? 'The change falls within the measured normal variation.'
        : rule.verdict === 'insufficient' ? 'Coverage is too limited to estimate normal variation.'
          : 'The change exceeds the measured normal variation.');
      details('Noise check, earlier cycles and contributing rows', rule);
    }
  }
  function quality() {
    const q = record.step_results.data_quality;
    if (!q) return;
    info(q.headline);
    q.findings.forEach(f => {
      info(f.question);
      if (f.answers.length) grid(['Possible answer', 'Comparison change', 'Change removed (%)', 'Status'],
        f.answers.map(a => [a.label, display(a.change_if_answered), display(a.observed_change_removed_pct), a.reason || a.status]));
    });
    details('Finding evidence, answer alternatives and source checks', q);
  }
  function breakdown() {
    const dec = record.step_results.decompose;
    if (!dec) return;
    info(dec.method);
    if (dec.mix_definition) info(dec.mix_definition);
    if (dec.quantity_unavailable) info('Product IDs and positive, complete unit totals are needed for the matched-product formulas.');
    if (dec.lmdi) {
      info(dec.lmdi.aov_definition);
      if (dec.lmdi.unavailable) info(dec.lmdi.unavailable);
      grid(['Measure', 'Baseline', 'Current'], [
        ['Orders', ...dec.lmdi.orders.map(display)],
        ['Average order value', ...dec.lmdi.aov.map(display)]
      ]);
    }
    grid(['Driver', 'Contribution', 'Share of net change (%)'],
      [...dec.drivers.map(d => [d.label || d.id, d.contribution, display(d.share_pct)]), [dec.residual_kind === 'decimal_rounding' ? 'Decimal rounding residual' : 'Residual', dec.residual, '']]);
    if (dec.product_attribution?.length) {
      const products = el('details');
      products.append(el('summary', 'Per-product contributions, including new and lost products'));
      const host = el('div', undefined, 'scroll');
      products.append(host);
      panel.append(products);
      table(host, ['Product', 'Presence', 'Change', 'Price', 'Volume', 'Mix'],
        dec.product_attribution.map(p => [display(p.product), p.kind, p.change,
          display(p.components.price), display(p.components.volume), display(p.components.mix)]));
    }
    details('Confirmed factor definitions and row evidence', dec);
  }
  function where() {
    const location = record.step_results.locate;
    if (!location) return;
    const segments = location.segments;
    if (segments.method) info(segments.method);
    grid(['Segment', 'Presence', 'Contribution', 'Rows before', 'Rows after'],
      [...segments.top.map(s => [s.key.map(display).join(' / ') || 'All rows', s.kind, s.change,
        s.rows_a, s.rows_b]), ['All others', '', segments.all_others.change, '', '']]);
    grid(['Bucket start', 'Observed metric', 'Rows'], location.timing.buckets.map(b => [b.start, display(b.value), b.rows]));
    info(location.timing.point.status === 'candidate'
      ? 'Candidate level shift at ' + location.timing.point.start + ' · ' + location.timing.point.size_per_bucket + ' per bucket.'
      : location.timing.point.reason);
    details('Concentration, hierarchy, one-off events and timing evidence', location);
  }
  function ranked() {
    const result = record.step_results.hypotheses;
    if (!result) return;
    if (record.review_changed) {
      info('Source findings changed. Refresh the data-quality review before using this ranking.');
      return;
    }
    if (result.ranked.length) grid(['Test', 'Support', 'Net-change share (%)', 'Robustness', 'Unique share (%)'],
      result.ranked.map(h => [h.label + ' · ' + h.id, h.support, display(h.share_pct),
        h.robustness.label, display(h.unique_credit_pct)]));
    else info('The provider proposed no eligible business tests.');
    info('Combined explained share ' + display(result.combined_explained_pct) + '% · Unexplained ' + display(result.unexplained_pct) + '%.');
    details('Evidence for and against, overlaps, decoys and sensitivity', result);
  }
  function annotationEditor() {
    record.next_checks.forEach(info);
    if (record.annotations.length) grid(['Reported event', 'Start', 'End', 'Scope', 'Source'],
      record.annotations.map(a => [a.event_type, a.start, a.end, a.scope, a.source]));
    const editor = el('details');
    editor.append(el('summary', 'Add a dated event'));
    panel.append(editor);
    const type = control('What kind of event?', 'select',
      ['price','promotion','launch','stockout','outage','campaign','policy','seasonality','holiday','other'].map(k => [k,k]), editor);
    const start = control('Started on','date',[],editor);
    const end = control('Ended on','date',[],editor);
    const scope = control('Scope (for example, all or a segment name)','text',[],editor);
    const source = control('Who or what reported this?','text',[],editor);
    const note = control('Optional note','text',[],editor);
    action('Save reported event', async () => {
      record = await post(root + record.id + '/annotations', {actor:actor(), spec:{
        event_type:type.value, start:start.value, end:end.value || start.value, scope:scope.value,
        source:source.value, note:note.value}});
      render();
    }, editor);
  }
  function render() {
    panel.hidden = false;
    panel.replaceChildren(el('h2', titles[record.stage]));
    if (record.preliminary) panel.append(el('strong', 'PRELIMINARY · Source findings or coverage questions are open.'));
    if (record.step_error) info(record.step_error);
    const link = el('a','Open verified comparison and SQL');
    link.href = record.comparison.query;
    panel.append(link);
    const dashboard = el('a', 'Open dashboard and exports');
    dashboard.href = '/investigations/' + encodeURIComponent(record.id) + '/dashboard';
    const presentationLink = el('p');
    presentationLink.append(dashboard);
    panel.append(presentationLink);
    if (record.stale) {
      info('The approved source comparison changed. Start a new investigation from a current result.');
      return;
    }
    if (record.stage === 'define') {
      compare();
      action('Check the observed change', step());
    } else if (record.stage === 'noise_pause') {
      compare();
      action('Continue despite normal variation', step(false,true));
    } else if (record.stage === 'decompose') {
      compare();
      record.definition_questions.forEach(info);
      action(record.definition_questions.length ? 'Continue with segment movement only' : 'Compute driver contributions', step(true));
    } else if (record.stage === 'locate') {
      breakdown();
      action('Locate the movement',step());
    } else if (record.stage === 'data_quality') {
      where();
      quality();
      const reviewedQuality = record.step_results.data_quality;
      const artifactWarning = reviewedQuality?.data_artifact_priority === true;
      action(!reviewedQuality ? 'Compute data-quality alternatives' :
        artifactWarning ? 'Continue with the data-quality warning' : 'Acknowledge reviewed data issues',
        reviewedQuality ? step(true, artifactWarning) : step());
    } else if (record.stage === 'context') {
      annotationEditor();
      action('Context reviewed',step(true));
    } else if (record.stage === 'hypotheses') {
      quality();
      action('Propose and test possible reasons',step());
    } else if (record.stage === 'present') {
      quality();
      ranked();
      action('Check and present the explanation',step());
    } else if (record.stage === 'completed') {
      compare();
      breakdown();
      where();
      quality();
      ranked();
      record.step_results.present.claims.forEach(c => info(c.label + ' · ' + c.text));
      record.step_results.present.limitations.forEach(info);
      record.step_results.present.next_checks.forEach(info);
      action('Replay with saved inputs', async () => {
        const replay = await post(root + record.id + '/replay', {actor:actor()});
        info(replay.identical_result ? 'Replay matched the recorded result.' : 'Replay differs. Review the audit.');
      });
    } else {
      quality();
    }
    if (record.verification.length) grid(['Verification', 'Outcome'], record.verification.map(c => [c.check,c.status]));
    details('Investigation audit and evidence', record);
  }

  launcher.onclick = () => {
    panel.hidden = false;
    panel.replaceChildren(el('h2','Investigate this change'));
    const spec = question.plan.broad_spec;
    spec.periods.forEach(p => info(p.label + ' · ' + p.start + ' through ' + p.end + ' (end excluded)'));
    const columns = [['','No grouping'], ...Object.entries(project?.schema || {}).flatMap(([alias, cols]) =>
      cols.map(c => [alias + '.' + c.id, alias + ' · ' + c.name]))];
    const metrics = [['','Ask for a driver definition'], ...(project?.definitions?.metrics || [])
      .filter(m => m.status === 'confirmed' && m.id !== spec.metric_ids[0] && !m.spec.currency)
      .map(m => [m.id,m.spec.name])];
    const group = control('Where should we look?', 'select', columns);
    const orders = control('Confirmed order measure for orders × AOV (LMDI)', 'select', metrics);
    const quantity = control('Confirmed quantity measure for product price, volume and mix', 'select', metrics);
    const product = control('Product column for price, volume and mix', 'select', columns);
    const pack = control('Business context', 'select', [['general','General'],['ecommerce','E-commerce'],['fintech','Fintech'],['travel','Travel / experiences']]);
    const advanced = el('details');
    advanced.append(el('summary','Calendar, second dimension and confirmed factor tree'));
    panel.append(advanced);
    const child = control('Drill down into', 'select',columns, advanced);
    const bucket = control('Timing bucket','select',['day','week','month','quarter','year'].map(x => [x,x]),advanced);
    const week = control('Week start (Monday is zero)','number',[],advanced);
    const fiscal = control('First fiscal month (January is one)','number',[],advanced);
    const custom = el('textarea');
    custom.placeholder = 'Optional reviewed JSON options, such as factors or prior_cycles';
    advanced.append(custom);
    const confirmed = control('I confirm these periods are complete and comparable', 'checkbox');
    action('Start investigation', async () => {
      if (!confirmed.checked) throw Error('Confirm the comparison before starting.');
      if (orders.value && quantity.value) throw Error('Select orders × AOV or product price, volume and mix for this investigation.');
      if (quantity.value && !product.value) throw Error('Select the product column for price, volume and mix.');
      const plan = {dimensions:[group.value,child.value].filter(Boolean), hierarchy: Boolean(group.value && child.value),
        orders_metric:orders.value || null, quantity_metric:quantity.value || null,
        product_dimension:quantity.value ? product.value : null, comparable:true, pack:pack.value, bucket:bucket.value,
        week_start:week.value ? Number(week.value) : null, fiscal_year_start:fiscal.value ? Number(fiscal.value) : null,
        ...(custom.value.trim() ? JSON.parse(custom.value) : {})};
      record = await post('/api/analysis/questions/' + question.id + '/investigations', {actor:actor(),spec:plan});
      render();
    });
    const saved = control('Saved investigation ID', 'text', [], advanced);
    action('Open saved investigation', async () => {
      record = await api(root + encodeURIComponent(saved.value));
      render();
    }, advanced);
  };
  document.addEventListener('analysis-project-opened', event => { project = event.detail; });
  document.addEventListener('analysis-result', event => {
    question = event.detail;
    launcher.hidden = question.module !== 6 || question.plan?.broad_spec?.operation !== 'comparison'
      || !['verified','preliminary','blocked'].includes(question.status) || !question.completed_at;
  });
})();

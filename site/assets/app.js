(function () {
  'use strict';

  const state = {
    data: null,
    contribRange: 24,
  };
  const charts = new Map();
  const numberFormat = new Intl.NumberFormat('en-US');
  const compactFormat = new Intl.NumberFormat('en-US', {
    notation: 'compact',
    maximumFractionDigits: 1,
  });

  const HTML_ESCAPES = {
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  };

  function escapeHtml(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, (char) => HTML_ESCAPES[char]);
  }

  function formatNumber(value) {
    return numberFormat.format(value == null ? 0 : value);
  }

  function compactNumber(value) {
    return compactFormat.format(value == null ? 0 : value);
  }

  function formatPercent(value) {
    if (value == null || Number.isNaN(value)) return 'n/a';
    return `${Math.round(value * 1000) / 10}%`;
  }

  function formatUtc(value) {
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) return value || 'n/a';
    return parsed.toLocaleString('en-GB', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
      timeZone: 'UTC',
    });
  }

  function rgba(color, alpha) {
    const value = String(color || '').trim();
    if (!value) return `rgba(128, 128, 128, ${alpha})`;
    if (value.startsWith('#')) {
      let hex = value.slice(1);
      if (hex.length === 3) {
        hex = hex.split('').map((char) => char + char).join('');
      }
      const parsed = Number.parseInt(hex, 16);
      if (Number.isNaN(parsed)) return `rgba(128, 128, 128, ${alpha})`;
      return `rgba(${(parsed >> 16) & 255}, ${(parsed >> 8) & 255}, ${parsed & 255}, ${alpha})`;
    }
    return value;
  }

  function chartColors() {
    const styles = getComputedStyle(document.documentElement);
    const read = (name) => styles.getPropertyValue(name).trim();
    return {
      text: read('--text'),
      muted: read('--muted'),
      border: read('--border'),
      grid: read('--grid'),
      surface: read('--surface-solid'),
      tooltipBg: read('--tooltip-bg'),
      green: read('--green'),
      greenBright: read('--green-bright'),
      blue: read('--blue'),
      amber: read('--amber'),
      coral: read('--coral'),
      purple: read('--purple'),
      cyan: read('--cyan'),
      slate: read('--slate'),
      indigo: read('--indigo'),
    };
  }

  async function loadData() {
    const names = ['meta', 'github', 'trac', 'events', 'proposals'];
    const entries = await Promise.all(
      names.map(async (name) => {
        const response = await fetch(`./data/${name}.json`, { cache: 'no-store' });
        if (!response.ok) {
          throw new Error(`Failed to load ${name}.json (${response.status})`);
        }
        return [name, await response.json()];
      })
    );
    state.data = Object.fromEntries(entries);
  }

  function axisBase(colors) {
    return {
      axisLine: { lineStyle: { color: colors.border } },
      axisTick: { show: false },
      axisLabel: { color: colors.muted, fontSize: 11 },
      splitLine: { lineStyle: { color: colors.grid } },
      nameTextStyle: { color: colors.muted, fontSize: 11 },
    };
  }

  function tooltipBase(colors, trigger) {
    return {
      trigger: trigger || 'axis',
      backgroundColor: colors.tooltipBg,
      borderColor: colors.border,
      borderWidth: 1,
      padding: [10, 12],
      textStyle: { color: colors.text, fontSize: 12 },
      extraCssText: 'border-radius: 12px; box-shadow: 0 14px 34px rgba(0, 0, 0, 0.22);',
      axisPointer: { type: 'line', lineStyle: { color: colors.border } },
    };
  }

  function legendBase(colors) {
    return {
      type: 'scroll',
      top: 0,
      left: 0,
      right: 0,
      itemWidth: 10,
      itemHeight: 10,
      itemGap: 14,
      icon: 'roundRect',
      textStyle: { color: colors.muted, fontSize: 11 },
      pageIconColor: colors.green,
      pageTextStyle: { color: colors.muted },
    };
  }

  function defaultZoomStart(dates, monthsBack) {
    if (!dates || dates.length <= monthsBack) return 0;
    return ((dates.length - monthsBack) / dates.length) * 100;
  }

  function zoomBase(colors, start) {
    return [
      { type: 'inside', start, end: 100, minValueSpan: 6 },
      {
        type: 'slider',
        start,
        end: 100,
        height: 16,
        bottom: 4,
        borderColor: colors.border,
        backgroundColor: 'transparent',
        fillerColor: rgba(colors.green, 0.14),
        handleStyle: { color: colors.green, borderColor: colors.green },
        moveHandleStyle: { color: colors.green },
        textStyle: { color: colors.muted, fontSize: 10 },
        dataBackground: {
          lineStyle: { color: colors.border },
          areaStyle: { color: rgba(colors.slate, 0.12) },
        },
        selectedDataBackground: {
          lineStyle: { color: colors.green },
          areaStyle: { color: rgba(colors.green, 0.18) },
        },
      },
    ];
  }

  function axisNumberTooltip(params) {
    if (!params || !params.length) return '';
    const header = `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(params[0].axisValue)}</div>`;
    const rows = params
      .map((item) => {
        const value = item.value == null ? 0 : item.value;
        return `<div style="display:flex;align-items:center;justify-content:space-between;gap:18px;min-width:160px"><span>${item.marker}${escapeHtml(item.seriesName)}</span><b>${formatNumber(value)}</b></div>`;
      })
      .join('');
    return header + rows;
  }

  function emptyChartOption(colors, message) {
    return {
      title: {
        text: message,
        left: 'center',
        top: 'middle',
        textStyle: { color: colors.muted, fontSize: 13, fontWeight: 500 },
      },
    };
  }

  function flowOption(colors, monthly, options) {
    const opts = options || {};
    const dates = monthly.dates || [];
    const egress = opts.egress || [];
    const series = [
      {
        name: 'Opened',
        type: 'bar',
        data: monthly.opened || [],
        barMaxWidth: 12,
        itemStyle: { color: colors.blue, borderRadius: [3, 3, 0, 0] },
        emphasis: { focus: 'series' },
      },
      ...egress.map((part, index) => ({
        name: part.name,
        type: 'bar',
        stack: 'egress',
        data: part.data || [],
        barMaxWidth: 12,
        itemStyle: {
          color: part.color,
          borderRadius: index === egress.length - 1 ? [3, 3, 0, 0] : [0, 0, 0, 0],
        },
        emphasis: { focus: 'series' },
      })),
      {
        name: 'Open backlog',
        type: 'line',
        yAxisIndex: 1,
        data: monthly.open_total || [],
        smooth: true,
        symbol: 'none',
        lineStyle: { width: 2.5, color: colors.indigo },
        itemStyle: { color: colors.indigo },
        areaStyle: { color: rgba(colors.indigo, 0.07) },
      },
    ];
    return {
      animationDuration: 500,
      grid: { left: 10, right: 12, top: 36, bottom: 54, containLabel: true },
      legend: legendBase(colors),
      tooltip: {
        ...tooltipBase(colors, 'axis'),
        formatter: axisNumberTooltip,
      },
      xAxis: {
        type: 'category',
        data: dates,
        boundaryGap: true,
        ...axisBase(colors),
        splitLine: { show: false },
        axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
      },
      yAxis: [
        {
          type: 'value',
          ...axisBase(colors),
          axisLabel: {
            color: colors.muted,
            fontSize: 11,
            formatter: (value) => compactNumber(value),
          },
        },
        {
          type: 'value',
          position: 'right',
          ...axisBase(colors),
          splitLine: { show: false },
          axisLabel: {
            color: colors.muted,
            fontSize: 11,
            formatter: (value) => compactNumber(value),
          },
        },
      ],
      dataZoom: zoomBase(colors, defaultZoomStart(dates, opts.monthsBack || 60)),
      series,
    };
  }

  function releasesOption(colors, releases) {
    if (!releases || !releases.length) return emptyChartOption(colors, 'No release data yet');
    const typeMeta = [
      { key: 'feature', name: 'Feature', y: 0, color: colors.green, size: 11, showLabel: true },
      { key: 'patch', name: 'Patch', y: 1, color: colors.blue, size: 6, showLabel: false },
      { key: 'prerelease', name: 'Prerelease', y: 2, color: colors.amber, size: 5, showLabel: false },
    ];
    const series = typeMeta.map((meta) => {
      const points = releases
        .filter((release) => release.type === meta.key)
        .map((release) => [release.date, meta.y, release.version, release.url]);
      return {
        name: meta.name,
        type: 'scatter',
        data: points,
        symbolSize: meta.size,
        itemStyle: { color: meta.color, opacity: meta.key === 'patch' ? 0.85 : 1 },
        label: meta.showLabel
          ? {
              show: true,
              position: 'top',
              distance: 4,
              formatter: (params) => params.data[2],
              color: colors.muted,
              fontSize: 10,
              fontWeight: 650,
            }
          : { show: false },
        labelLayout: meta.showLabel ? { hideOverlap: true } : undefined,
        emphasis: { scale: 1.6 },
      };
    });
    const timestamps = releases
      .map((release) => new Date(`${release.date}T00:00:00Z`).getTime())
      .filter((value) => !Number.isNaN(value));
    const minTime = timestamps.length ? Math.min(...timestamps) : Date.now() - 10 * 365 * 86400000;
    const maxTime = timestamps.length ? Math.max(...timestamps) : Date.now();
    const cutoff = maxTime - 10 * 365 * 86400000;
    const start =
      maxTime > minTime
        ? Math.max(0, Math.min(100, ((Math.max(cutoff, minTime) - minTime) / (maxTime - minTime)) * 100))
        : 0;
    return {
      animationDuration: 500,
      grid: { left: 10, right: 18, top: 30, bottom: 44, containLabel: true },
      legend: legendBase(colors),
      tooltip: {
        ...tooltipBase(colors, 'item'),
        formatter(params) {
          const point = params.data || [];
          return `<div style="font-weight:750">${escapeHtml(point[2] || params.name)}</div><div style="color:${colors.muted}">${escapeHtml(params.seriesName)} · ${escapeHtml(point[0] || '')}</div>`;
        },
      },
      xAxis: {
        type: 'time',
        ...axisBase(colors),
        splitLine: { show: false },
        axisLabel: {
          color: colors.muted,
          fontSize: 10,
          formatter: '{yyyy}',
          hideOverlap: true,
        },
      },
      yAxis: {
        type: 'category',
        data: ['Feature', 'Patch', 'Prerelease'],
        inverse: true,
        ...axisBase(colors),
        axisLine: { show: false },
        splitLine: { show: false },
        axisLabel: { color: colors.muted, fontSize: 10 },
      },
      dataZoom: [
        { type: 'inside', start, end: 100 },
        {
          type: 'slider',
          start,
          end: 100,
          height: 14,
          bottom: 2,
          borderColor: colors.border,
          backgroundColor: 'transparent',
          fillerColor: rgba(colors.green, 0.14),
          handleStyle: { color: colors.green },
          textStyle: { color: colors.muted, fontSize: 10 },
          dataBackground: {
            lineStyle: { color: colors.border },
            areaStyle: { color: rgba(colors.slate, 0.10) },
          },
          selectedDataBackground: {
            lineStyle: { color: colors.green },
            areaStyle: { color: rgba(colors.green, 0.16) },
          },
        },
      ],
      series,
    };
  }

  function allMonthDates(seriesList) {
    const set = new Set();
    seriesList.forEach((series) => {
      (series.dates || []).forEach((item) => set.add(item));
    });
    return Array.from(set).sort();
  }

  function alignValues(dates, sourceDates, values) {
    const map = new Map();
    (sourceDates || []).forEach((key, index) => map.set(key, values[index]));
    return dates.map((key) => (map.has(key) ? map.get(key) : null));
  }

  function contributorsOption(colors, data) {
    const trac = data.trac.monthly;
    const django = data.github.django.monthly;
    const other = data.github.org.other.monthly;
    const allDates = allMonthDates([trac, django, other]);
    const limit = state.contribRange === 'all' ? 0 : Number(state.contribRange);
    const dates = limit ? allDates.slice(-limit) : allDates;
    const definitions = [
      { name: 'Trac', color: colors.green, source: trac },
      { name: 'django/django', color: colors.blue, source: django },
      { name: 'Other django/*', color: colors.amber, source: other },
    ];
    const series = definitions.map((definition) => ({
      name: definition.name,
      type: 'line',
      data: alignValues(dates, definition.source.dates, definition.source.contributors),
      smooth: true,
      symbol: 'none',
      connectNulls: true,
      lineStyle: { width: 2.2, color: definition.color },
      itemStyle: { color: definition.color },
      emphasis: { focus: 'series' },
    }));
    return {
      animationDuration: 500,
      grid: { left: 8, right: 14, top: 36, bottom: 12, containLabel: true },
      legend: legendBase(colors),
      tooltip: {
        ...tooltipBase(colors, 'axis'),
        formatter: axisNumberTooltip,
      },
      xAxis: {
        type: 'category',
        data: dates,
        boundaryGap: false,
        ...axisBase(colors),
        splitLine: { show: false },
        axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
      },
      yAxis: {
        type: 'value',
        min: 0,
        ...axisBase(colors),
        axisLabel: {
          color: colors.muted,
          fontSize: 11,
          formatter: (value) => compactNumber(value),
        },
      },
      series,
    };
  }

  function aiOption(colors, ai) {
    const monthly = (ai && ai.monthly) || { dates: [] };
    const dates = monthly.dates || [];
    if (!dates.length) return emptyChartOption(colors, 'No AI disclosure data yet');
    const usedValues = monthly.used || [];
    const notUsedValues = monthly.not_used || [];
    const undisclosedValues = monthly.undisclosed || [];
    const shares = dates.map((_, index) => {
      const used = usedValues[index] || 0;
      const notUsed = notUsedValues[index] || 0;
      const disclosed = used + notUsed;
      return disclosed ? Math.round((used / disclosed) * 1000) / 10 : null;
    });
    return {
      animationDuration: 500,
      grid: { left: 8, right: 14, top: 38, bottom: 16, containLabel: true },
      legend: legendBase(colors),
      tooltip: {
        ...tooltipBase(colors, 'axis'),
        formatter(params) {
          if (!params || !params.length) return '';
          const index = params[0].dataIndex;
          const used = usedValues[index] || 0;
          const notUsed = notUsedValues[index] || 0;
          const undisclosed = undisclosedValues[index] || 0;
          const share = shares[index];
          const markerFor = (name) => {
            const match = params.find((item) => item.seriesName === name);
            return match ? match.marker : '';
          };
          const rows = [
            `<div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor('AI tools used')}AI tools used</span><b>${formatNumber(used)}</b></div>`,
            `<div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor('No AI tools')}No AI tools</span><b>${formatNumber(notUsed)}</b></div>`,
            `<div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor('No disclosure')}No disclosure</span><b>${formatNumber(undisclosed)}</b></div>`,
            `<div style="display:flex;justify-content:space-between;gap:20px;margin-top:4px"><span>${markerFor('AI share (%)')}AI share of disclosed</span><b>${share == null ? 'n/a' : `${share}%`}</b></div>`,
          ];
          return `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(params[0].axisValue)}</div>${rows.join('')}`;
        },
      },
      xAxis: {
        type: 'category',
        data: dates,
        boundaryGap: true,
        ...axisBase(colors),
        splitLine: { show: false },
        axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
      },
      yAxis: [
        {
          type: 'value',
          min: 0,
          ...axisBase(colors),
          axisLabel: {
            color: colors.muted,
            fontSize: 11,
            formatter: (value) => compactNumber(value),
          },
        },
        {
          type: 'value',
          position: 'right',
          min: 0,
          max: 100,
          ...axisBase(colors),
          splitLine: { show: false },
          axisLabel: {
            color: colors.muted,
            fontSize: 11,
            formatter: '{value}%',
          },
        },
      ],
      series: [
        {
          name: 'AI tools used',
          type: 'bar',
          stack: 'prs',
          data: usedValues,
          barMaxWidth: 20,
          itemStyle: { color: colors.purple },
          emphasis: { focus: 'series' },
        },
        {
          name: 'No AI tools',
          type: 'bar',
          stack: 'prs',
          data: notUsedValues,
          barMaxWidth: 20,
          itemStyle: { color: colors.cyan },
          emphasis: { focus: 'series' },
        },
        {
          name: 'No disclosure',
          type: 'bar',
          stack: 'prs',
          data: undisclosedValues,
          barMaxWidth: 20,
          itemStyle: { color: rgba(colors.slate, 0.35) },
          emphasis: { focus: 'series' },
        },
        {
          name: 'AI share (%)',
          type: 'line',
          yAxisIndex: 1,
          data: shares,
          smooth: true,
          symbol: 'circle',
          symbolSize: 5,
          connectNulls: false,
          lineStyle: { width: 2.4, color: colors.amber },
          itemStyle: { color: colors.amber },
        },
      ],
    };
  }

  function patchOption(colors, trac) {
    const monthly = trac.monthly || { dates: [] };
    const dates = monthly.dates || [];
    const withPatch = monthly.closed_with_patch || [];
    const withoutPatch = monthly.closed_without_patch || [];
    const shares = dates.map((_, index) => {
      const total = (withPatch[index] || 0) + (withoutPatch[index] || 0);
      return total ? Math.round(((withoutPatch[index] || 0) / total) * 1000) / 10 : null;
    });
    return {
      animationDuration: 500,
      grid: { left: 8, right: 14, top: 36, bottom: 50, containLabel: true },
      legend: legendBase(colors),
      tooltip: {
        ...tooltipBase(colors, 'axis'),
        formatter(params) {
          if (!params || !params.length) return '';
          const index = params[0].dataIndex;
          const withCount = withPatch[index] || 0;
          const withoutCount = withoutPatch[index] || 0;
          const total = withCount + withoutCount;
          const shareValue = total ? `${Math.round((withoutCount / total) * 1000) / 10}%` : 'n/a';
          const markerFor = (name) => {
            const match = params.find((item) => item.seriesName === name);
            return match ? match.marker : '';
          };
          return `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(params[0].axisValue)}</div>
            <div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor('With patch')}With patch</span><b>${formatNumber(withCount)}</b></div>
            <div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor('Without patch')}Without patch</span><b>${formatNumber(withoutCount)}</b></div>
            <div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor('Share without patch')}Share without patch</span><b>${shareValue}</b></div>`;
        },
      },
      xAxis: {
        type: 'category',
        data: dates,
        boundaryGap: true,
        ...axisBase(colors),
        splitLine: { show: false },
        axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
      },
      yAxis: [
        {
          type: 'value',
          min: 0,
          ...axisBase(colors),
          axisLabel: {
            color: colors.muted,
            fontSize: 11,
            formatter: (value) => compactNumber(value),
          },
        },
        {
          type: 'value',
          position: 'right',
          min: 0,
          max: 100,
          ...axisBase(colors),
          splitLine: { show: false },
          axisLabel: {
            color: colors.muted,
            fontSize: 11,
            formatter: '{value}%',
          },
        },
      ],
      dataZoom: zoomBase(colors, defaultZoomStart(dates, 60)),
      series: [
        {
          name: 'With patch',
          type: 'bar',
          stack: 'closed',
          data: withPatch,
          barMaxWidth: 14,
          itemStyle: { color: colors.green, borderRadius: [2, 2, 0, 0] },
          emphasis: { focus: 'series' },
        },
        {
          name: 'Without patch',
          type: 'bar',
          stack: 'closed',
          data: withoutPatch,
          barMaxWidth: 14,
          itemStyle: { color: colors.coral, borderRadius: [2, 2, 0, 0] },
          emphasis: { focus: 'series' },
        },
        {
          name: 'Share without patch',
          type: 'line',
          yAxisIndex: 1,
          data: shares,
          smooth: true,
          symbol: 'none',
          lineStyle: { width: 2.2, color: colors.amber },
          itemStyle: { color: colors.amber },
        },
      ],
    };
  }

  function resolutionOption(colors, rows) {
    const data = rows || [];
    return {
      animationDuration: 500,
      grid: { left: 8, right: 18, top: 36, bottom: 8, containLabel: true },
      legend: legendBase(colors),
      tooltip: {
        ...tooltipBase(colors, 'axis'),
        formatter(params) {
          if (!params || !params.length) return '';
          const row = data[params[0].dataIndex];
          if (!row) return '';
          const markerFor = (name) => {
            const match = params.find((item) => item.seriesName === name);
            return match ? match.marker : '';
          };
          return `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(row.resolution)}</div>
            <div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor('With patch')}With patch</span><b>${formatNumber(row.with_patch)}</b></div>
            <div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor('Without patch')}Without patch</span><b>${formatNumber(row.without_patch)}</b></div>
            <div style="display:flex;justify-content:space-between;gap:20px;margin-top:4px"><span>Total</span><b>${formatNumber(row.total)}</b></div>`;
        },
      },
      xAxis: {
        type: 'value',
        ...axisBase(colors),
        axisLabel: {
          color: colors.muted,
          fontSize: 11,
          formatter: (value) => compactNumber(value),
        },
      },
      yAxis: {
        type: 'category',
        data: data.map((row) => row.resolution),
        inverse: true,
        ...axisBase(colors),
        axisLine: { show: false },
        splitLine: { show: false },
        axisLabel: { color: colors.text, fontSize: 11 },
      },
      series: [
        {
          name: 'With patch',
          type: 'bar',
          stack: 'resolution',
          data: data.map((row) => row.with_patch),
          barMaxWidth: 18,
          itemStyle: { color: colors.green },
        },
        {
          name: 'Without patch',
          type: 'bar',
          stack: 'resolution',
          data: data.map((row) => row.without_patch),
          barMaxWidth: 18,
          itemStyle: { color: colors.coral },
        },
      ],
    };
  }

  function openTypeOption(colors, summary) {
    const entries = Object.entries(summary.open_by_type || {}).sort((a, b) => b[1] - a[1]);
    const total = entries.reduce((sum, entry) => sum + entry[1], 0);
    return {
      tooltip: {
        ...tooltipBase(colors, 'item'),
        formatter: (params) =>
          `${params.marker}${escapeHtml(params.name)}<br><b>${formatNumber(params.value)}</b> · ${params.percent}%`,
      },
      legend: {
        type: 'scroll',
        bottom: 0,
        left: 'center',
        icon: 'circle',
        itemWidth: 9,
        itemHeight: 9,
        textStyle: { color: colors.muted, fontSize: 11 },
      },
      title: {
        text: formatNumber(total),
        subtext: 'open tickets',
        left: 'center',
        top: '34%',
        textAlign: 'center',
        textStyle: { color: colors.text, fontSize: 24, fontWeight: 800 },
        subtextStyle: { color: colors.muted, fontSize: 11 },
      },
      series: [
        {
          type: 'pie',
          radius: ['50%', '72%'],
          center: ['50%', '45%'],
          avoidLabelOverlap: true,
          itemStyle: { borderColor: colors.surface, borderWidth: 2, borderRadius: 4 },
          label: { show: false },
          labelLine: { show: false },
          emphasis: { scale: true, scaleSize: 4 },
          data: entries.map(([name, value]) => ({ name, value })),
          color: [colors.green, colors.blue, colors.amber, colors.slate, colors.purple, colors.coral],
        },
      ],
    };
  }

  function openFlagsOption(colors, summary) {
    const flags = summary.open_flags || {};
    const rows = [
      ['Has patch', flags.has_patch || 0, colors.green],
      ['No patch', flags.no_patch || 0, colors.slate],
      ['Needs better patch', flags.needs_better_patch || 0, colors.amber],
      ['Needs tests', flags.needs_tests || 0, colors.blue],
      ['Needs docs', flags.needs_docs || 0, colors.cyan],
      ['Needs attention', flags.needs_attention || 0, colors.coral],
      ['Easy pickings', flags.easy_pickings || 0, colors.purple],
    ];
    return {
      animationDuration: 500,
      grid: { left: 8, right: 44, top: 8, bottom: 8, containLabel: true },
      tooltip: {
        ...tooltipBase(colors, 'item'),
        formatter: (params) =>
          `${params.marker}${escapeHtml(params.name)}<br><b>${formatNumber(params.value)}</b> open tickets`,
      },
      xAxis: { type: 'value', show: false },
      yAxis: {
        type: 'category',
        inverse: true,
        data: rows.map(([name]) => name),
        ...axisBase(colors),
        axisLine: { show: false },
        splitLine: { show: false },
        axisLabel: { color: colors.text, fontSize: 11 },
      },
      series: [
        {
          type: 'bar',
          barWidth: 16,
          data: rows.map(([, value, color]) => ({
            value,
            itemStyle: { color, borderRadius: [0, 4, 4, 0] },
          })),
          label: {
            show: true,
            position: 'right',
            color: colors.muted,
            fontSize: 11,
            formatter: (params) => formatNumber(params.value),
          },
        },
      ],
    };
  }

  function componentsOption(colors, items) {
    const rows = items || [];
    return {
      animationDuration: 500,
      grid: { left: 8, right: 44, top: 6, bottom: 6, containLabel: true },
      tooltip: {
        ...tooltipBase(colors, 'item'),
        formatter: (params) =>
          `${escapeHtml(params.name)}<br><b>${formatNumber(params.value)}</b> open tickets`,
      },
      xAxis: { type: 'value', show: false },
      yAxis: {
        type: 'category',
        inverse: true,
        data: rows.map((row) => row.component),
        ...axisBase(colors),
        axisLine: { show: false },
        splitLine: { show: false },
        axisLabel: { color: colors.text, fontSize: 11, width: 150, overflow: 'truncate' },
      },
      series: [
        {
          type: 'bar',
          barWidth: 14,
          data: rows.map((row) => row.count),
          itemStyle: {
            color: {
              type: 'linear',
              x: 0,
              y: 0,
              x2: 1,
              y2: 0,
              colorStops: [
                { offset: 0, color: rgba(colors.green, 0.55) },
                { offset: 1, color: colors.green },
              ],
            },
            borderRadius: [0, 4, 4, 0],
          },
          label: {
            show: true,
            position: 'right',
            color: colors.muted,
            fontSize: 11,
            formatter: (params) => formatNumber(params.value),
          },
        },
      ],
    };
  }

  function triageQueuesOption(colors, trac) {
    const queues = trac.summary.triage_queues || [];
    const palette = {
      unreviewed: colors.amber,
      needs_patch: colors.blue,
      needs_review: colors.green,
      waiting_on_author: colors.coral,
      ready_for_checkin: colors.purple,
      design_decision_needed: colors.cyan,
      someday_maybe: colors.slate,
    };
    return {
      animationDuration: 500,
      grid: { left: 8, right: 44, top: 6, bottom: 6, containLabel: true },
      tooltip: {
        ...tooltipBase(colors, 'item'),
        formatter: (params) => {
          const row = queues[params.dataIndex];
          return `<b>${escapeHtml(row.queue)}</b><br>${escapeHtml(row.description)}<br><b>${formatNumber(row.count)}</b> open tickets`;
        },
      },
      xAxis: { type: 'value', show: false },
      yAxis: {
        type: 'category',
        inverse: true,
        data: queues.map((row) => row.queue),
        ...axisBase(colors),
        axisLine: { show: false },
        splitLine: { show: false },
        axisLabel: { color: colors.text, fontSize: 11 },
      },
      series: [
        {
          type: 'bar',
          barWidth: 16,
          data: queues.map((row) => ({
            value: row.count,
            itemStyle: { color: palette[row.key] || colors.slate, borderRadius: [0, 4, 4, 0] },
          })),
          label: {
            show: true,
            position: 'right',
            color: colors.muted,
            fontSize: 11,
            formatter: (params) => formatNumber(params.value),
          },
        },
      ],
    };
  }

  function stagesOption(colors, stages) {
    const rows = stages || [];
    const palette = {
      final: colors.green,
      accepted: colors.cyan,
      draft: colors.blue,
      rejected: colors.coral,
      superseded: colors.purple,
      withdrawn: colors.slate,
    };
    return {
      animationDuration: 500,
      grid: { left: 8, right: 44, top: 6, bottom: 6, containLabel: true },
      tooltip: {
        ...tooltipBase(colors, 'item'),
        formatter: (params) => {
          const row = rows[params.dataIndex];
          return `<b>${escapeHtml(row.stage)}</b><br><b>${formatNumber(row.count)}</b> DEP documents`;
        },
      },
      xAxis: { type: 'value', show: false },
      yAxis: {
        type: 'category',
        inverse: true,
        data: rows.map((row) => row.stage),
        ...axisBase(colors),
        axisLine: { show: false },
        splitLine: { show: false },
        axisLabel: {
          color: colors.text,
          fontSize: 11,
          formatter: (value) => value.charAt(0).toUpperCase() + value.slice(1),
        },
      },
      series: [
        {
          type: 'bar',
          barWidth: 16,
          data: rows.map((row) => ({
            value: row.count,
            itemStyle: { color: palette[row.stage] || colors.slate, borderRadius: [0, 4, 4, 0] },
          })),
          label: {
            show: true,
            position: 'right',
            color: colors.muted,
            fontSize: 11,
            formatter: (params) => formatNumber(params.value),
          },
        },
      ],
    };
  }

  function shortStatus(name) {
    return name
      .replace('Idea refinement - Team creation - For approval', 'Idea refinement')
      .replace('Working solution - Review - Feedback', 'Working solution')
      .replace('Needs maintainer (Django only)', 'Needs maintainer');
  }

  function boardOption(colors, board) {
    const statuses = (board && board.statuses) || [];
    const palette = {
      Idea: colors.blue,
      'Idea refinement - Team creation - For approval': colors.cyan,
      'In progress': colors.amber,
      'Working solution - Review - Feedback': colors.purple,
      'Needs maintainer (Django only)': colors.coral,
      Done: colors.green,
    };
    return {
      animationDuration: 500,
      grid: { left: 8, right: 44, top: 6, bottom: 6, containLabel: true },
      tooltip: {
        ...tooltipBase(colors, 'item'),
        formatter: (params) => {
          const row = statuses[params.dataIndex];
          return `<b>${escapeHtml(row.name)}</b><br>${escapeHtml(row.description)}<br><b>${formatNumber(row.count)}</b> board items`;
        },
      },
      xAxis: { type: 'value', show: false },
      yAxis: {
        type: 'category',
        inverse: true,
        data: statuses.map((row) => shortStatus(row.name)),
        ...axisBase(colors),
        axisLine: { show: false },
        splitLine: { show: false },
        axisLabel: { color: colors.text, fontSize: 11 },
      },
      series: [
        {
          type: 'bar',
          barWidth: 16,
          data: statuses.map((row) => ({
            value: row.count,
            itemStyle: { color: palette[row.name] || colors.slate, borderRadius: [0, 4, 4, 0] },
          })),
          label: {
            show: true,
            position: 'right',
            color: colors.muted,
            fontSize: 11,
            formatter: (params) => formatNumber(params.value),
          },
        },
      ],
    };
  }

  function newFeatureOption(colors, trac) {
    const monthly = trac.monthly || { dates: [] };
    const dates = monthly.dates || [];
    return {
      animationDuration: 500,
      grid: { left: 8, right: 14, top: 36, bottom: 46, containLabel: true },
      legend: legendBase(colors),
      tooltip: {
        ...tooltipBase(colors, 'axis'),
        formatter: axisNumberTooltip,
      },
      xAxis: {
        type: 'category',
        data: dates,
        boundaryGap: true,
        ...axisBase(colors),
        splitLine: { show: false },
        axisLabel: { color: colors.muted, fontSize: 11, hideOverlap: true },
      },
      yAxis: [
        {
          type: 'value',
          min: 0,
          ...axisBase(colors),
          axisLabel: {
            color: colors.muted,
            fontSize: 11,
            formatter: (value) => compactNumber(value),
          },
        },
        {
          type: 'value',
          position: 'right',
          min: 0,
          ...axisBase(colors),
          splitLine: { show: false },
          axisLabel: {
            color: colors.muted,
            fontSize: 11,
            formatter: (value) => compactNumber(value),
          },
        },
      ],
      dataZoom: zoomBase(colors, defaultZoomStart(dates, 60)),
      series: [
        {
          name: 'Opened',
          type: 'bar',
          data: monthly.new_feature_opened || [],
          barMaxWidth: 12,
          itemStyle: { color: colors.green, borderRadius: [3, 3, 0, 0] },
          emphasis: { focus: 'series' },
        },
        {
          name: 'Closed',
          type: 'bar',
          data: monthly.new_feature_closed || [],
          barMaxWidth: 12,
          itemStyle: { color: colors.coral, borderRadius: [3, 3, 0, 0] },
          emphasis: { focus: 'series' },
        },
        {
          name: 'Open New feature tickets',
          type: 'line',
          yAxisIndex: 1,
          data: monthly.new_feature_open_total || [],
          smooth: true,
          symbol: 'none',
          lineStyle: { width: 2.4, color: colors.indigo },
          itemStyle: { color: colors.indigo },
          areaStyle: { color: rgba(colors.indigo, 0.07) },
        },
      ],
    };
  }

  function repoActivityOption(colors, repos) {
    const rows = (repos || [])
      .slice()
      .sort((a, b) => b.opened_90d + b.closed_90d - (a.opened_90d + a.closed_90d))
      .slice(0, 12);
    return {
      animationDuration: 500,
      grid: { left: 8, right: 46, top: 34, bottom: 6, containLabel: true },
      legend: legendBase(colors),
      tooltip: {
        ...tooltipBase(colors, 'axis'),
        formatter(params) {
          if (!params || !params.length) return '';
          const row = rows[params[0].dataIndex];
          if (!row) return '';
          const markerFor = (name) => {
            const match = params.find((item) => item.seriesName === name);
            return match ? match.marker : '';
          };
          return `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(row.full_name)}</div>
            <div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor('Opened')}Opened</span><b>${formatNumber(row.opened_90d)}</b></div>
            <div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor('Closed')}Closed</span><b>${formatNumber(row.closed_90d)}</b></div>
            <div style="display:flex;justify-content:space-between;gap:20px"><span>Total</span><b>${formatNumber(row.opened_90d + row.closed_90d)}</b></div>`;
        },
      },
      xAxis: { type: 'value', show: false },
      yAxis: {
        type: 'category',
        inverse: true,
        data: rows.map((row) => row.full_name),
        ...axisBase(colors),
        axisLine: { show: false },
        splitLine: { show: false },
        axisLabel: { color: colors.text, fontSize: 11, width: 150, overflow: 'truncate' },
      },
      series: [
        {
          name: 'Opened',
          type: 'bar',
          stack: 'activity',
          data: rows.map((row) => row.opened_90d),
          barWidth: 14,
          itemStyle: { color: colors.green },
        },
        {
          name: 'Closed',
          type: 'bar',
          stack: 'activity',
          data: rows.map((row) => row.closed_90d),
          barWidth: 14,
          itemStyle: { color: colors.coral },
          label: {
            show: true,
            position: 'right',
            color: colors.muted,
            fontSize: 11,
            formatter: (params) => {
              const row = rows[params.dataIndex];
              return row ? formatNumber(row.opened_90d + row.closed_90d) : '';
            },
          },
        },
      ],
    };
  }

  function repoOpenOption(colors, repos) {
    const rows = (repos || [])
      .slice()
      .sort((a, b) => b.open_issues + b.open_prs - (a.open_issues + a.open_prs))
      .filter((repo) => repo.open_issues + repo.open_prs > 0)
      .slice(0, 12);
    return {
      animationDuration: 500,
      grid: { left: 8, right: 46, top: 34, bottom: 6, containLabel: true },
      legend: legendBase(colors),
      tooltip: {
        ...tooltipBase(colors, 'axis'),
        formatter(params) {
          if (!params || !params.length) return '';
          const row = rows[params[0].dataIndex];
          if (!row) return '';
          const markerFor = (name) => {
            const match = params.find((item) => item.seriesName === name);
            return match ? match.marker : '';
          };
          return `<div style="font-weight:750;margin-bottom:6px">${escapeHtml(row.full_name)}</div>
            <div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor('Open issues')}Open issues</span><b>${formatNumber(row.open_issues)}</b></div>
            <div style="display:flex;justify-content:space-between;gap:20px"><span>${markerFor('Open PRs')}Open PRs</span><b>${formatNumber(row.open_prs)}</b></div>
            <div style="display:flex;justify-content:space-between;gap:20px"><span>Total open</span><b>${formatNumber(row.open_issues + row.open_prs)}</b></div>`;
        },
      },
      xAxis: { type: 'value', show: false },
      yAxis: {
        type: 'category',
        inverse: true,
        data: rows.map((row) => row.full_name),
        ...axisBase(colors),
        axisLine: { show: false },
        splitLine: { show: false },
        axisLabel: { color: colors.text, fontSize: 11, width: 150, overflow: 'truncate' },
      },
      series: [
        {
          name: 'Open issues',
          type: 'bar',
          stack: 'open',
          data: rows.map((row) => row.open_issues),
          barWidth: 14,
          itemStyle: { color: colors.green },
        },
        {
          name: 'Open PRs',
          type: 'bar',
          stack: 'open',
          data: rows.map((row) => row.open_prs),
          barWidth: 14,
          itemStyle: { color: colors.blue },
          label: {
            show: true,
            position: 'right',
            color: colors.muted,
            fontSize: 11,
            formatter: (params) => {
              const row = rows[params.dataIndex];
              return row ? formatNumber(row.open_issues + row.open_prs) : '';
            },
          },
        },
      ],
    };
  }

  function renderSummary(data) {
    const meta = data.meta;
    const sources = meta.sources || {};
    const tracSummary = data.trac.summary;
    const djangoSummary = data.github.django.summary;
    const orgSummary = data.github.org.summary;
    const ai = data.github.django.ai;
    const deps = data.proposals.repos['django/deps'];
    const newFeatures = data.proposals.repos['django/new-features'];
    const board = newFeatures.board;

    document.getElementById('freshness-text').textContent = `Updated ${formatUtc(meta.generated_at)} UTC`;
    document.getElementById('freshness').title = 'Data refreshes daily at 00:00 UTC';
    document.getElementById('hero-meta').innerHTML = `
      <span class="hero-chip"><b>${formatNumber(sources.repos)}</b> django/* repos</span>
      <span class="hero-chip"><b>${formatNumber(sources.github_items)}</b> GitHub items</span>
      <span class="hero-chip"><b>${formatNumber(sources.trac_tickets)}</b> Trac tickets</span>
      <span class="hero-chip"><b>${formatNumber(sources.releases)}</b> Django releases</span>
      <span class="hero-chip"><b>${formatNumber(board.total)}</b> feature ideas</span>
    `;

    const useRecentAi = ai.recent_90d.disclosed > 0;
    const aiShare = useRecentAi ? ai.recent_90d.used_share : ai.summary.used_share;
    const aiUsed = useRecentAi ? ai.recent_90d.used : ai.summary.used;
    const aiDisclosed = useRecentAi ? ai.recent_90d.disclosed : ai.summary.disclosed;
    const statusCount = (name) => {
      const found = (board.statuses || []).find((status) => status.name === name);
      return found ? found.count : 0;
    };

    const cards = [
      {
        accent: 'green',
        label: 'Open Trac tickets',
        value: formatNumber(tracSummary.open),
        sub: `${formatNumber(tracSummary.opened_90d)} opened · ${formatNumber(tracSummary.fixed_90d)} fixed · ${formatNumber(tracSummary.closed_not_fixed_90d)} other closed in 90d`,
      },
      {
        accent: 'blue',
        label: 'Open django/django PRs',
        value: formatNumber(djangoSummary.open_prs),
        sub: `${formatNumber(djangoSummary.opened_90d)} opened · ${formatNumber(djangoSummary.resolved_90d)} merged · ${formatNumber(djangoSummary.closed_unmerged_90d)} closed unmerged in 90d`,
      },
      {
        accent: 'amber',
        label: 'GitHub contributors 90d',
        value: formatNumber(orgSummary.active_contributors['90d']),
        sub: `django/django ${formatNumber(djangoSummary.active_contributors['90d'])} · Trac ${formatNumber(tracSummary.active_contributors['90d'])}`,
      },
      {
        accent: 'purple',
        label: 'AI-assisted PR share',
        value: formatPercent(aiShare),
        sub: `Self-reported · ${formatNumber(aiUsed)} of ${formatNumber(aiDisclosed)} disclosed in 90d`,
      },
      {
        accent: 'coral',
        label: 'Closed without patch',
        value: formatPercent(tracSummary.closed_without_patch_share),
        sub: `${formatNumber(tracSummary.closed_without_patch)} of ${formatNumber(tracSummary.closed)} closed Trac tickets`,
      },
      {
        accent: 'cyan',
        label: 'Feature ideas on board',
        value: formatNumber(board.open),
        sub: `Idea ${formatNumber(statusCount('Idea'))} · Refine ${formatNumber(statusCount('Idea refinement - Team creation - For approval'))} · In progress ${formatNumber(statusCount('In progress'))} · Review ${formatNumber(statusCount('Working solution - Review - Feedback'))}`,
      },
    ];
    document.getElementById('stat-grid').innerHTML = cards
      .map(
        (card) => `<article class="stat-card accent-${card.accent}">
          <div class="stat-label">${escapeHtml(card.label)}</div>
          <div class="stat-value">${escapeHtml(card.value)}</div>
          <div class="stat-sub">${escapeHtml(card.sub)}</div>
        </article>`
      )
      .join('');

    const contributorSources = [
      { label: 'Trac', data: tracSummary.active_contributors },
      { label: 'django/django', data: djangoSummary.active_contributors },
      { label: 'Other django/*', data: data.github.org.other.summary.active_contributors },
    ];
    document.getElementById('contrib-stats').innerHTML = contributorSources
      .map(
        (source) => `<div class="mini-stat">
          <span class="mini-label">${escapeHtml(source.label)}</span>
          <span class="mini-value">${formatNumber(source.data['90d'])}</span>
          <span class="mini-sub">30d ${formatNumber(source.data['30d'])} · 1y ${formatNumber(source.data['365d'])}</span>
        </div>`
      )
      .join('');

    document.getElementById('ai-stats').innerHTML = `
      <div class="mini-stat">
        <span class="mini-label">AI tools used</span>
        <span class="mini-value">${formatNumber(ai.summary.used)}</span>
        <span class="mini-sub">recent 90d ${formatNumber(ai.recent_90d.used)}</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">No AI tools</span>
        <span class="mini-value">${formatNumber(ai.summary.not_used)}</span>
        <span class="mini-sub">recent 90d ${formatNumber(ai.recent_90d.not_used)}</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">AI share of disclosed</span>
        <span class="mini-value">${formatPercent(ai.summary.used_share)}</span>
        <span class="mini-sub">recent 90d ${formatPercent(ai.recent_90d.used_share)}</span>
      </div>
    `;

    document.getElementById('patch-stats').innerHTML = `
      <div class="mini-stat">
        <span class="mini-label">Without patch</span>
        <span class="mini-value">${formatPercent(tracSummary.closed_without_patch_share)}</span>
        <span class="mini-sub">${formatNumber(tracSummary.closed_without_patch)} of ${formatNumber(tracSummary.closed)} closed</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">With patch</span>
        <span class="mini-value">${formatNumber(tracSummary.closed_with_patch)}</span>
        <span class="mini-sub">of ${formatNumber(tracSummary.closed)} closed</span>
      </div>
      <div class="mini-stat">
        <span class="mini-label">Fixed without patch</span>
        <span class="mini-value">${formatNumber(tracSummary.fixed_without_patch)}</span>
        <span class="mini-sub">fixed with patch ${formatNumber(tracSummary.fixed_with_patch)}</span>
      </div>
    `;
  }

  function renderReleases(data) {
    const list = document.getElementById('release-list');
    const recent = (data.events.releases || []).slice().reverse().slice(0, 8);
    list.innerHTML = recent
      .map(
        (release) => `<a class="release-row" href="${escapeHtml(release.url)}" target="_blank" rel="noopener">
          <span><span class="release-version">${escapeHtml(release.version)}</span><span class="release-kind">${escapeHtml(release.type)}</span></span>
          <span>${escapeHtml(release.date)}</span>
        </a>`
      )
      .join('');
  }

  function openItemsHtml(items, emptyText) {
    if (!items || !items.length) {
      return `<div class="proposal-item"><span style="color: var(--muted); font-size: 0.82rem">${escapeHtml(emptyText || 'No open items.')}</span></div>`;
    }
    return items
      .map((item) => {
        const labels = (item.labels || [])
          .slice(0, 4)
          .map((label) => `<span class="label-chip">${escapeHtml(label)}</span>`)
          .join('');
        return `<div class="proposal-item">
          <a href="${escapeHtml(item.url)}" target="_blank" rel="noopener">#${escapeHtml(item.number)} ${escapeHtml(item.title)}</a>
          <div class="proposal-meta">
            ${item.is_pr ? '<span class="pr-badge">PR</span>' : ''}
            <span>${escapeHtml(item.author || 'ghost')}</span>
            <span>updated ${escapeHtml(item.updated || item.created || 'n/a')}</span>
            ${item.comments ? `<span>${formatNumber(item.comments)} comments</span>` : ''}
            ${labels}
          </div>
        </div>`;
      })
      .join('');
  }

  function renderProposals(data) {
    const grid = document.getElementById('proposal-grid');
    const deps = data.proposals.repos['django/deps'];
    const newFeatures = data.proposals.repos['django/new-features'];
    const stageCount = (name) => {
      const found = (deps.stages || []).find((stage) => stage.stage === name);
      return found ? found.count : 0;
    };
    const board = newFeatures.board;
    const statusCount = (name) => {
      const found = (board.statuses || []).find((status) => status.name === name);
      return found ? found.count : 0;
    };
    const labelCount = (name) => {
      const found = (newFeatures.labels || []).find((label) => label.name === name);
      return found ? found.count : 0;
    };
    const preferredLabels = ['Django Core', 'Third Party Package', 'Needs team', 'Needs requirements'];
    const otherLabels = (newFeatures.labels || [])
      .filter((label) => !preferredLabels.includes(label.name))
      .slice(0, 4);
    const labelTags = [
      ...preferredLabels.map((name) => ({ name, count: labelCount(name) })),
      ...otherLabels,
    ]
      .map(
        (label) => `<span class="process-tag">${escapeHtml(label.name)} <b>${formatNumber(label.count)}</b></span>`
      )
      .join('');

    grid.innerHTML = `
      <article class="card proposal-card">
        <div class="card-head">
          <div>
            <h3><a href="${escapeHtml(deps.html_url)}" target="_blank" rel="noopener">${escapeHtml(deps.full_name)}</a></h3>
            <p>${escapeHtml(deps.description || 'Django Enhancement Proposals')}. Stages come from the DEP repository directories. Open PRs are proposals in review.</p>
          </div>
          <span class="tag blue">DEPs</span>
        </div>
        <div class="proposal-stats">
          <div class="proposal-stat"><div class="label">Final</div><div class="value">${formatNumber(stageCount('final'))}</div></div>
          <div class="proposal-stat"><div class="label">Accepted</div><div class="value">${formatNumber(stageCount('accepted'))}</div></div>
          <div class="proposal-stat"><div class="label">Draft</div><div class="value">${formatNumber(stageCount('draft'))}</div></div>
          <div class="proposal-stat"><div class="label">Open PRs</div><div class="value">${formatNumber(deps.summary.open_prs)}</div></div>
        </div>
        <div class="chart process-chart" id="chart-proposal-deps"></div>
        <div class="process-heading">Open DEP pull requests and issues</div>
        <div class="proposal-list">${openItemsHtml(deps.open_items, 'No open DEP items.')}</div>
        <div class="process-note">${formatNumber(deps.open_items.length)} open items shown. Hover the chart for DEP stage counts.</div>
      </article>
      <article class="card proposal-card">
        <div class="card-head">
          <div>
            <h3><a href="${escapeHtml(newFeatures.html_url)}" target="_blank" rel="noopener">${escapeHtml(newFeatures.full_name)}</a></h3>
            <p>${escapeHtml(newFeatures.description || 'New feature proposals')}. Pipeline stages come from the public <a class="inline-link" href="${escapeHtml(board.url)}" target="_blank" rel="noopener">New Features board</a>.</p>
          </div>
          <span class="tag purple">Board</span>
        </div>
        <div class="proposal-stats">
          <div class="proposal-stat"><div class="label">Open on board</div><div class="value">${formatNumber(board.open)}</div></div>
          <div class="proposal-stat"><div class="label">Done</div><div class="value">${formatNumber(board.done)}</div></div>
          <div class="proposal-stat"><div class="label">Needs team</div><div class="value">${formatNumber(labelCount('Needs team'))}</div></div>
          <div class="proposal-stat"><div class="label">Oldest open</div><div class="value">${formatNumber(newFeatures.summary.oldest_open_days)}d</div></div>
        </div>
        <div class="chart process-chart" id="chart-proposal-new-features"></div>
        <div class="process-heading">Labels on open ideas</div>
        <div class="process-tags">${labelTags}</div>
        <div class="process-note">Oldest open idea started ${escapeHtml(newFeatures.summary.oldest_open)}. Hover board stages for the official descriptions.</div>
        <div class="proposal-list">${openItemsHtml(newFeatures.open_items, 'No open ideas.')}</div>
        <div class="process-note">Showing the ${newFeatures.open_items.length} most recently updated of ${formatNumber(newFeatures.summary.open_issues)} open issues.</div>
      </article>
    `;
  }

  function renderTable(data) {
    const tbody = document.getElementById('repo-table-body');
    if (!tbody) return;
    const repos = (data.github.repos || []).slice().sort((a, b) => {
      const activityA = a.opened_90d + a.closed_90d;
      const activityB = b.opened_90d + b.closed_90d;
      if (activityB !== activityA) return activityB - activityA;
      return b.total - a.total;
    });
    tbody.innerHTML = repos
      .map((repo) => {
        const searchText = `${repo.full_name} ${repo.description || ''}`.toLowerCase();
        const badges = [
          repo.archived ? '<span class="small-badge">archived</span>' : '',
          repo.fork ? '<span class="small-badge">fork</span>' : '',
        ]
          .filter(Boolean)
          .join(' ');
        return `<tr data-search="${escapeHtml(searchText)}">
          <td class="repo-cell">
            <a class="repo-link" href="${escapeHtml(repo.html_url)}" target="_blank" rel="noopener">${escapeHtml(repo.full_name)} ${badges}</a>
            ${repo.description ? `<div class="repo-desc">${escapeHtml(repo.description)}</div>` : ''}
          </td>
          <td>${formatNumber(repo.open_issues)}</td>
          <td>${formatNumber(repo.open_prs)}</td>
          <td>${formatNumber(repo.closed_issues)}</td>
          <td>${formatNumber(repo.closed_prs)}</td>
          <td>${formatNumber(repo.opened_90d)}</td>
          <td>${formatNumber(repo.closed_90d)}</td>
          <td>${formatNumber(repo.contributors_90d)}</td>
          <td>${escapeHtml(repo.latest_activity || 'n/a')}</td>
        </tr>`;
      })
      .join('');
  }

  function setChart(id, builder) {
    if (!window.echarts) return;
    const element = document.getElementById(id);
    if (!element) return;
    let chart = charts.get(id);
    if (!chart) {
      chart = window.echarts.init(element, null, { renderer: 'canvas' });
      charts.set(id, chart);
    }
    chart.setOption(builder(chartColors()), true);
  }

  function renderCharts() {
    if (!state.data) return;
    const { github, trac, events, proposals } = state.data;
    setChart('chart-trac-flow', (colors) =>
      flowOption(colors, trac.monthly, {
        monthsBack: 60,
        egress: [
          { name: 'Fixed', data: trac.monthly.fixed, color: colors.green },
          { name: 'Closed not fixed', data: trac.monthly.closed_not_fixed, color: colors.coral },
          { name: 'No resolution', data: trac.monthly.closed_no_resolution, color: colors.slate },
        ],
      })
    );
    setChart('chart-django-flow', (colors) =>
      flowOption(colors, github.django.monthly, {
        monthsBack: 60,
        egress: [
          { name: 'Merged', data: github.django.monthly.resolved, color: colors.green },
          { name: 'Closed unmerged', data: github.django.monthly.closed_unmerged, color: colors.coral },
        ],
      })
    );
    setChart('chart-org-flow', (colors) =>
      flowOption(colors, github.org.monthly, {
        monthsBack: 60,
        egress: [
          { name: 'Resolved / merged', data: github.org.monthly.resolved, color: colors.green },
          { name: 'Closed other', data: github.org.monthly.closed_other, color: colors.coral },
        ],
      })
    );
    setChart('chart-releases', (colors) => releasesOption(colors, events.releases));
    setChart('chart-contributors', (colors) => contributorsOption(colors, state.data));
    setChart('chart-ai', (colors) => aiOption(colors, github.django.ai));
    setChart('chart-patch', (colors) => patchOption(colors, trac));
    setChart('chart-resolution', (colors) => resolutionOption(colors, trac.resolution_patch));
    setChart('chart-open-type', (colors) => openTypeOption(colors, trac.summary));
    setChart('chart-open-flags', (colors) => openFlagsOption(colors, trac.summary));
    setChart('chart-components', (colors) => componentsOption(colors, trac.summary.open_top_components));
    setChart('chart-triage-queues', (colors) => triageQueuesOption(colors, trac));
    setChart('chart-nf-open', (colors) => newFeatureOption(colors, trac));
    setChart('chart-repo-activity', (colors) => repoActivityOption(colors, github.repos));
    setChart('chart-repo-open', (colors) => repoOpenOption(colors, github.repos));
    setChart('chart-proposal-deps', (colors) => stagesOption(colors, proposals.repos['django/deps'].stages));
    setChart('chart-proposal-new-features', (colors) => boardOption(colors, proposals.repos['django/new-features'].board));
    charts.forEach((chart) => chart.resize());
  }

  function bindControls() {
    const themeToggle = document.getElementById('theme-toggle');
    themeToggle.addEventListener('click', () => {
      const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      document.documentElement.dataset.theme = next;
      try {
        localStorage.setItem('django-health-theme', next);
      } catch (error) {
        // Ignore storage errors in private browsing contexts.
      }
      renderCharts();
    });

    document.querySelectorAll('#contrib-range button').forEach((button) => {
      button.addEventListener('click', () => {
        state.contribRange = button.dataset.range === 'all' ? 'all' : Number(button.dataset.range);
        document.querySelectorAll('#contrib-range button').forEach((other) => {
          other.classList.toggle('active', other === button);
        });
        renderCharts();
      });
    });

    const search = document.getElementById('repo-search');
    search.addEventListener('input', () => {
      const query = search.value.trim().toLowerCase();
      document.querySelectorAll('#repo-table-body tr').forEach((row) => {
        const matches = !query || row.dataset.search.includes(query);
        row.style.display = matches ? '' : 'none';
      });
    });

    let resizeTimer = 0;
    window.addEventListener('resize', () => {
      window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(() => {
        charts.forEach((chart) => chart.resize());
      }, 120);
    });
  }

  async function boot() {
    bindControls();
    try {
      await loadData();
      renderSummary(state.data);
      renderReleases(state.data);
      renderProposals(state.data);
      renderTable(state.data);
      renderCharts();
    } catch (error) {
      console.error(error);
      const banner = document.getElementById('error-banner');
      banner.hidden = false;
      banner.textContent = `Could not load dashboard data: ${error.message}. Serve the site over HTTP to load the JSON files.`;
      document.getElementById('freshness-text').textContent = 'Data unavailable';
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();

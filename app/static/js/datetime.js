(() => {
  'use strict';

  const dateTimeFormatter = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hourCycle: 'h23',
  });
  const timeFormatter = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hourCycle: 'h23',
  });

  function asDate(value) {
    if (!value) return null;
    const date = value instanceof Date ? value : new Date(value);
    return Number.isFinite(date.getTime()) ? date : null;
  }

  function formatParts(formatter, date) {
    return Object.fromEntries(
      formatter.formatToParts(date).map(({type, value}) => [type, value]),
    );
  }

  function formatDateTime(value) {
    const date = asDate(value);
    if (!date) return '—';
    const parts = formatParts(dateTimeFormatter, date);
    return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}:${parts.second}`;
  }

  function formatTime(value = new Date()) {
    const date = asDate(value);
    if (!date) return '—';
    const parts = formatParts(timeFormatter, date);
    return `${parts.hour}:${parts.minute}:${parts.second}`;
  }

  window.HKCDateTime = Object.freeze({formatDateTime, formatTime});
})();

(function () {
  const sidebar = document.getElementById('appSidebar');
  const toggle = document.getElementById('sidebarToggle');
  if (!sidebar || !toggle) return;

  const storageKey = 'fb-sidebar-state';
  const groupKey = 'fb-sidebar-groups';

  function readState(key, fallback) {
    try {
      return JSON.parse(localStorage.getItem(key)) || fallback;
    } catch (_) {
      return fallback;
    }
  }

  function saveState(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch (_) {
      // Storage can be unavailable in private browsing.
    }
  }

  const savedSidebar = readState(storageKey, {collapsed: false});
  const savedGroups = readState(groupKey, {});

  function setSidebarCollapsed(collapsed) {
    document.body.classList.toggle('sidebar-collapsed', collapsed);
    toggle.setAttribute('aria-expanded', String(!collapsed));
    const icon = toggle.querySelector('i');
    icon.classList.toggle('fa-angles-left', !collapsed);
    icon.classList.toggle('fa-angles-right', collapsed);
    saveState(storageKey, {collapsed: collapsed});
  }

  function setGroup(group, expanded) {
    const button = group.querySelector('.sidebar-group-toggle');
    group.classList.toggle('is-collapsed', !expanded);
    button.setAttribute('aria-expanded', String(expanded));
    const state = readState(groupKey, {});
    state[group.dataset.group] = expanded;
    saveState(groupKey, state);
  }

  document.querySelectorAll('.sidebar-group').forEach(function (group) {
    const isSaved = Object.prototype.hasOwnProperty.call(savedGroups, group.dataset.group);
    const expanded = isSaved ? savedGroups[group.dataset.group] : true;
    setGroup(group, expanded);

    group.querySelector('.sidebar-group-toggle').addEventListener('click', function () {
      if (document.body.classList.contains('sidebar-collapsed') && window.innerWidth > 900) {
        setSidebarCollapsed(false);
      }
      setGroup(group, !group.classList.contains('is-collapsed'));
    });
  });

  toggle.addEventListener('click', function () {
    setSidebarCollapsed(!document.body.classList.contains('sidebar-collapsed'));
  });

  setSidebarCollapsed(savedSidebar.collapsed);

  const currentPath = window.location.pathname.replace(/\/+$/, '') || '/';
  document.querySelectorAll('.sidebar-group-links .nav-link').forEach(function (link) {
    const linkPath = new URL(link.href, window.location.origin).pathname.replace(/\/+$/, '') || '/';
    if (currentPath === linkPath || (linkPath !== '/' && currentPath.startsWith(linkPath + '/'))) {
      link.classList.add('active');
      setGroup(link.closest('.sidebar-group'), true);
    }
  });
})();

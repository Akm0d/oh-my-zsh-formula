{%- set configured_defaults = salt['pillar.get']('oh-my-zsh', none) -%}
{%- if configured_defaults is none -%}
  {%- set defaults = {} -%}
{%- elif configured_defaults is not mapping -%}
  {%- set _ = salt['test.exception']("Pillar 'oh-my-zsh' must be a mapping; received malformed data") -%}
{%- else -%}
  {%- set defaults = configured_defaults -%}
{%- endif -%}

{%- set users = defaults.get('users', {}) -%}
{%- if users is none -%}
  {%- set users = {} -%}
{%- elif users is not mapping -%}
  {%- set _ = salt['test.exception']("Pillar 'oh-my-zsh:users' must be a mapping") -%}
{%- endif -%}

{%- set default_plugins = defaults.get('plugins', none) -%}
{%- if default_plugins is none -%}
  {%- set default_plugins = [] -%}
{%- elif default_plugins is string -%}
  {%- set default_plugins = default_plugins.split() -%}
{%- elif default_plugins is mapping -%}
  {%- set _ = salt['test.exception']("Pillar 'oh-my-zsh:plugins' must be a whitespace-delimited string or a list") -%}
{%- elif default_plugins is sequence -%}
  {%- set default_plugins = default_plugins | list -%}
{%- else -%}
  {%- set _ = salt['test.exception']("Pillar 'oh-my-zsh:plugins' must be a whitespace-delimited string or a list") -%}
{%- endif -%}
{%- for plugin in default_plugins -%}
  {%- if plugin is not string -%}
    {%- set _ = salt['test.exception']("Each entry in pillar 'oh-my-zsh:plugins' must be a string") -%}
  {%- endif -%}
{%- endfor -%}

include:
  - oh-my-zsh.zsh
{% for username, user in users.items() %}

{%- if user is not mapping -%}
  {%- set _ = salt['test.exception']("Pillar data for user '" ~ username ~ "' in 'oh-my-zsh:users' must be a mapping") -%}
{%- endif -%}

{%- set user_info = salt['user.info'](username) -%}
{%- set user_home_folder = user_info.home -%}
{%- set primary_group = salt['file.gid_to_group'](user_info.gid) -%}
{%- set group = user.get('group', primary_group) -%}
{%- set user_plugins = user.get('plugins', default_plugins) -%}
{%- if user_plugins is none -%}
  {%- set user_plugins = [] -%}
{%- elif user_plugins is string -%}
  {%- set user_plugins = user_plugins.split() -%}
{%- elif user_plugins is mapping -%}
  {%- set _ = salt['test.exception']("Pillar 'oh-my-zsh:users:" ~ username ~ ":plugins' must be a whitespace-delimited string or a list") -%}
{%- elif user_plugins is sequence -%}
  {%- set user_plugins = user_plugins | list -%}
{%- else -%}
  {%- set _ = salt['test.exception']("Pillar 'oh-my-zsh:users:" ~ username ~ ":plugins' must be a whitespace-delimited string or a list") -%}
{%- endif -%}
{%- for plugin in user_plugins -%}
  {%- if plugin is not string -%}
    {%- set _ = salt['test.exception']("Each entry in pillar 'oh-my-zsh:users:" ~ username ~ ":plugins' must be a string") -%}
  {%- endif -%}
{%- endfor -%}

change_shell_{{username}}:
  module.run:
    - name: user.chshell
    - m_name: {{ username }}
    - shell: /usr/bin/zsh
    - onlyif: "test -d {{ user_home_folder }} && test $(getent passwd {{ username }} | cut -d: -f7 ) != '/usr/bin/zsh'"

ignore_formula_created_filemode_changes_{{username}}:
  git.config_set:
    - name: core.fileMode
    - value: 'false'
    - repo: "{{ user_home_folder }}/.oh-my-zsh"
    - user: {{ username }}
    - onlyif: "test -d {{ user_home_folder }}/.oh-my-zsh/.git"
    - require:
      - pkg: zsh
    - require_in:
      - git: clone_oh_my_zsh_repo_{{username}}

clone_oh_my_zsh_repo_{{username}}:
  git.latest:
    - name: https://github.com/ohmyzsh/ohmyzsh.git
    - rev: master
    - force_reset: remote-changes
    - target: "{{ user_home_folder }}/.oh-my-zsh"
    - user: {{ username }}
    - onlyif: "test -d {{ user_home_folder }}"
    - require_in:
      - file: zshrc_{{username}}
    - require:
      - pkg: zsh

set_oh_my_zsh_folder_and_file_permissions_{{username}}:
  file.directory:
    - name: "{{ user_home_folder }}/.oh-my-zsh"
    - user: {{username}}
    - group: {{ group }}
    - makedirs: True
    - recurse:
      - user
      - group
    - require:
      - git: clone_oh_my_zsh_repo_{{username}}
    - require_in:
      - file: zshrc_{{username}}
    - onlyif: "test -d {{ user_home_folder }}"

zshrc_{{username}}:
  file.managed:
    - name: "{{ user_home_folder }}/.zshrc"
    - source: salt://oh-my-zsh/files/.zshrc.jinja2
    - user: {{ username }}
    - group: {{ group }}
    - mode: '0644'
    - template: jinja
    - onlyif: "test -d {{ user_home_folder }}"
    - context:
      theme:  {{ user.get('theme', defaults.get('theme', 'robbyrussell')) }}
      disable_auto_update: {{ user.get('disable-auto-update', defaults.get('disable-auto-update', True)) }}
      disable_update_prompt:  {{ user.get('disable-update-prompt', defaults.get('disable-update-prompt', False)) }}
      disable_untracked_files_dirty:  {{ user.get('disable-untracked-files-dirty', defaults.get('disable-untracked-files-dirty', False)) }}
      plugins:  {{ user_plugins | tojson }}
      history_max_command_length: {{ user.get('history-max-command-length', defaults.get('history-max-command-length', 1000)) }}
      home: "$HOME"

{% endfor %}

/etc/zsh:
  file.directory:
    - makedirs: True
    - require_in:
      - git: clone_oh_my_zsh_repo_global

clone_oh_my_zsh_repo_global:
  git.latest:
    - name: https://github.com/ohmyzsh/ohmyzsh.git
    - rev: master
    - force_reset: remote-changes
    - target: "/etc/zsh/.oh-my-zsh"
    - require_in:
      - file: zshrc_global
    - require:
      - pkg: zsh

zshrc_global:
  file.managed:
{% if salt['file.file_exists']('/etc/zshrc') %}
    - name: /etc/zshrc
{% else %}
    - name: /etc/zsh/zshrc
{% endif %}
    - source: salt://oh-my-zsh/files/.zshrc.jinja2
    - makedirs: True
    - mode: '0644'
    - template: jinja
    - context:
      theme:  {{ defaults.get('theme', 'robbyrussell') }}
      disable_auto_update: {{ defaults.get('disable-auto-update', True) }}
      disable_update_prompt:  {{ defaults.get('disable-update-prompt', False) }}
      disable_untracked_files_dirty:  {{ defaults.get('disable-untracked-files-dirty', False) }}
      plugins:  {{ default_plugins | tojson }}
      history_max_command_length: {{ defaults.get('history-max-command-length', 1000) }}
      home: /etc/zsh

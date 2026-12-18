uid=10000
gid=10000
data_dir=/opt/data
ssh_dir="${data_dir}/.ssh"
key_file="${ssh_dir}/hermes_ed25519"
tmp_key="${key_file}.tmp"

create_dir() {
  path="${data_dir}/$1"
  mode="$2"
  if [ ! -d "${path}" ]; then
    mkdir -p "${path}"
    chmod "${mode}" "${path}"
  fi
  chown "${uid}:${gid}" "${path}"
}

mkdir -p "${ssh_dir}"

for dir in audio_cache backups cron hooks image_cache logs logs/gateways memories pairing platforms platforms/pairing sessions skills; do
  create_dir "${dir}" 700
done

for dir in bin cache home plans sandboxes skins workspace; do
  create_dir "${dir}" 2775
done

cat /bootstrap-secrets/ssh_private_key > "${tmp_key}"
test -s "${tmp_key}"

if ! cmp -s "${tmp_key}" "${key_file}"; then
  mv "${tmp_key}" "${key_file}"
else
  rm "${tmp_key}"
fi

for dir in installs uv-cache; do
  mkdir -p "/deps/${dir}"
  chown "${uid}:${gid}" "/deps/${dir}"
done

for dir in installs cache/uv; do
  mkdir -p "${data_dir}/${dir}"
  find "${data_dir}/${dir}" -mindepth 1 -maxdepth 1 -exec rm -rf {} +
done

chmod 700 "${ssh_dir}"
chmod 600 "${key_file}"
chown -R "${uid}:${gid}" "${ssh_dir}"

# freeze the bundled-skill set: presence of this marker disables
# hermes' skills seeding sync (trimmed skills stay trimmed)
touch "${data_dir}/.no-bundled-skills"
chown "${uid}:${gid}" "${data_dir}/.no-bundled-skills"

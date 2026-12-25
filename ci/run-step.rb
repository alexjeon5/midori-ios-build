#!/usr/bin/env ruby
# frozen_string_literal: true
# Runs one `run:` step of a workflow or composite action in the midori-ios checkout, so the build and test logic
# stays in that repository and this one holds none of it.
#
#   ruby ci/run-step.rb [--quiet LOG] <workflow-or-action.yml> <step name>
#
# - The step runs from the current directory with `bash --noprofile --norc -eo pipefail`, like `shell: bash`.
# - Constant `env:` values of the step are set; values with `${{ }}` must already be in this process's environment
#   (the calling step maps them from secrets or inputs).
# - --quiet LOG sends everything the step prints to LOG and, on failure, prints only where errors are
#   (file name and line), never the lines themselves, because this repository's logs are public.
require 'yaml'
require 'tempfile'

quiet_log = nil
if ARGV.first == '--quiet'
  ARGV.shift
  quiet_log = ARGV.shift or abort('--quiet needs a log path')
end
file, name = ARGV
abort('usage: run-step.rb [--quiet LOG] <file.yml> <step name>') unless file && name
abort("not found: #{file}") unless File.file?(file)

doc = YAML.safe_load(File.read(file), aliases: true)
steps = if doc.dig('runs', 'steps')
          doc['runs']['steps']
        else
          (doc['jobs'] || {}).values.flat_map { |job| job['steps'] || [] }
        end
matches = steps.select { |s| s['name'] == name && s['run'] }
abort("step '#{name}' not found in #{file}") if matches.empty?
abort("step '#{name}' is not unique in #{file}") if matches.size > 1
step = matches.first
abort("step '#{name}' uses #{step['shell']}, not bash") if step['shell'] && step['shell'] != 'bash'
abort("step '#{name}' has a ${{ }} expression in its script") if step['run'].include?('${{')

env = {}
(step['env'] || {}).each do |key, value|
  text = value.to_s
  if text.include?('${{')
    warn "note: #{key} is not set by the caller" unless ENV.key?(key)
  else
    env[key] = text
  end
end

script = Tempfile.new(['step', '.sh'], ENV['RUNNER_TEMP'] || Dir.tmpdir)
script.write(step['run'])
script.close
File.chmod(0o600, script.path)

command = ['bash', '--noprofile', '--norc', '-eo', 'pipefail', script.path]
ok = if quiet_log
       File.write(quiet_log, '') unless File.exist?(quiet_log)
       system(env, *command, out: [quiet_log, 'a'], err: [:child, :out])
     else
       system(env, *command)
     end
status = $?.exitstatus || 1
script.unlink

if !ok && quiet_log
  puts "Step '#{name}' failed (exit #{status}). Error locations only; the full log stays on the runner."
  system('ruby', File.join(__dir__, 'error-locations.rb'), quiet_log)
end
exit(ok ? 0 : status)

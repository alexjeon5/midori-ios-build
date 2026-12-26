#!/usr/bin/env ruby
# frozen_string_literal: true
# Runs midori-ios's MidoriKit tests (`swift test --skip-build` with the skips its ios-integration.yml lists) with a
# watchdog: when no new test starts for KIT_STALL_MINUTES, the stuck test's stack is sampled, the test process is
# stopped, and the run starts again with that test skipped as well, so the rest of the suite still runs.
#
#   ruby ci/kit-test.rb <ios-integration.yml> <log>
#
# Run from ios/MidoriKit after `swift build --build-tests`. Prints only counts and test names. With KIT_LOG_KEY (a
# base64 PEM RSA public key) it also prints, between markers, an encrypted bundle of the failure lines, the stack
# samples and the log's tail, which only the key's holder can read; this repository's logs are public.
require 'yaml'
require 'open3'
require 'fileutils'
require 'base64'

workflow, log = ARGV
abort('usage: kit-test.rb <ios-integration.yml> <log>') unless workflow && log
doc = YAML.safe_load(File.read(workflow), aliases: true)
step = doc['jobs'].values.flat_map { |job| job['steps'] || [] }.find { |s| s['name'] == 'Swift test' }
abort("no 'Swift test' step in #{workflow}") unless step
skips = step['run'].scan(/--skip '([^']+)'/).flatten
stall = Integer(ENV.fetch('KIT_STALL_MINUTES', '6')) * 60
debug = File.join(ENV.fetch('RUNNER_TEMP', '/tmp'), 'kit-debug')
FileUtils.mkdir_p(debug)
File.write(log, '')
stalled = []
status = nil

5.times do |attempt|
  command = ['swift', 'test', '--skip-build'] + (skips + stalled.map { |t| t.sub(' ', '/') }).flat_map { |s| ['--skip', s] }
  File.open(log, 'a') { |f| f.puts("=== attempt #{attempt + 1}") }
  pid = spawn(*command, out: [log, 'a'], err: [:child, :out], pgroup: true)
  last = nil
  since = Time.now
  hung = nil
  loop do
    done = Process.wait(pid, Process::WNOHANG)
    if done
      status = $?.exitstatus
      break
    end
    sleep 15
    started = File.foreach(log, encoding: 'UTF-8', invalid: :replace, undef: :replace)
                  .grep(/Test Case '-\[[^\]]+\]' started/).last
    if started != last
      last = started
      since = Time.now
      next
    end
    next if Time.now - since < stall

    hung = last ? last[/'-\[([^\]]+)\]'/, 1] : 'unknown'
    puts "stalled #{(stall / 60)} min in: #{hung}"
    xctest = `pgrep -n xctest`.strip
    xctest = `pgrep -n -f MidoriKitPackageTests`.strip if xctest.empty?
    unless xctest.empty?
      system('sample', xctest, '5', '-file', File.join(debug, "stall-#{stalled.size + 1}.txt"),
             out: File::NULL, err: File::NULL)
    end
    Process.kill('KILL', -pid) rescue nil
    Process.wait(pid) rescue nil
    break
  end
  break unless hung

  stalled << hung
end

puts "stalled tests: #{stalled.empty? ? 'none' : stalled.join(', ')}"
text = File.read(log, encoding: 'UTF-8', invalid: :replace, undef: :replace)
puts text.scan(/Executed \d+ tests?, with (?:\d+ tests? skipped and )?\d+ failures? \(\d+ unexpected\)/).last
failed = text.scan(/Test Case '-\[([A-Za-z0-9_.]+ [A-Za-z0-9_]+)\]' failed/).flatten.uniq
puts "failed tests (#{failed.size}):"
failed.first(80).each { |name| puts "  #{name}" }

key = ENV['KIT_LOG_KEY'].to_s
unless key.empty?
  File.write(File.join(debug, 'failures.txt'),
             text.lines.select { |l| l.include?(': error: ') || l.include?(' failed') || l.include?('Fatal error') }
                 .first(4000).join)
  File.write(File.join(debug, 'tail.txt'), text.lines.last(400).join)
  File.write(File.join(debug, 'pub.pem'), Base64.decode64(key))
  openssl = Dir['/opt/homebrew/opt/openssl@3/bin/openssl', '/usr/local/opt/openssl@3/bin/openssl'].first || 'openssl'
  Dir.chdir(debug) do
    files = Dir['failures.txt', 'tail.txt', 'stall-*.txt']
    ok = system('tar', 'czf', 'bundle.tgz', *files) &&
         system(openssl, 'rand', '-out', 'k.bin', '32') &&
         system(openssl, 'enc', '-aes-256-cbc', '-pbkdf2', '-iter', '10000', '-salt', '-in', 'bundle.tgz',
                '-out', 'bundle.enc', '-pass', 'file:k.bin') &&
         system(openssl, 'pkeyutl', '-encrypt', '-pubin', '-inkey', 'pub.pem', '-pkeyopt', 'rsa_padding_mode:oaep',
                '-in', 'k.bin', '-out', 'k.enc')
    if ok
      puts '-----BEGIN KIT KEY-----'
      puts Base64.strict_encode64(File.binread('k.enc')).scan(/.{1,76}/)
      puts '-----END KIT KEY-----'
      puts '-----BEGIN KIT BUNDLE-----'
      puts Base64.strict_encode64(File.binread('bundle.enc')).scan(/.{1,76}/)
      puts '-----END KIT BUNDLE-----'
    else
      puts 'could not encrypt the bundle'
    end
    FileUtils.rm_f(%w[k.bin bundle.tgz])
  end
end
exit(stalled.empty? ? (status || 1) : 1)

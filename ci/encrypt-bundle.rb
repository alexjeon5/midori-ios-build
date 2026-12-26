#!/usr/bin/env ruby
# frozen_string_literal: true
# Encrypts files to the RSA public key in KIT_LOG_KEY (base64 PEM) and prints them base64 between markers, so a
# public log carries diagnostics that only the key's holder can read. Same format as kit-test.rb's bundle.
#
#   ruby ci/encrypt-bundle.rb <file>...
require 'base64'
require 'fileutils'
require 'tmpdir'

key = ENV['KIT_LOG_KEY'].to_s
exit 0 if key.empty?
files = ARGV.select { |f| File.file?(f) }
if files.empty?
  puts 'no files to encrypt'
  exit 0
end
openssl = Dir['/opt/homebrew/opt/openssl@3/bin/openssl', '/usr/local/opt/openssl@3/bin/openssl'].first || 'openssl'
Dir.mktmpdir do |dir|
  File.write(File.join(dir, 'pub.pem'), Base64.decode64(key))
  ok = system('tar', 'czf', File.join(dir, 'bundle.tgz'), *files) &&
       system(openssl, 'rand', '-out', File.join(dir, 'k.bin'), '32') &&
       system(openssl, 'enc', '-aes-256-cbc', '-pbkdf2', '-iter', '10000', '-salt', '-in', File.join(dir, 'bundle.tgz'),
              '-out', File.join(dir, 'bundle.enc'), '-pass', "file:#{File.join(dir, 'k.bin')}") &&
       system(openssl, 'pkeyutl', '-encrypt', '-pubin', '-inkey', File.join(dir, 'pub.pem'), '-pkeyopt',
              'rsa_padding_mode:oaep', '-in', File.join(dir, 'k.bin'), '-out', File.join(dir, 'k.enc'))
  abort('could not encrypt the bundle') unless ok
  puts "encrypted #{files.size} files"
  puts '-----BEGIN KIT KEY-----'
  puts Base64.strict_encode64(File.binread(File.join(dir, 'k.enc'))).scan(/.{1,76}/)
  puts '-----END KIT KEY-----'
  puts '-----BEGIN KIT BUNDLE-----'
  puts Base64.strict_encode64(File.binread(File.join(dir, 'bundle.enc'))).scan(/.{1,76}/)
  puts '-----END KIT BUNDLE-----'
end

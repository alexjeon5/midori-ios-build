#!/usr/bin/env ruby
# frozen_string_literal: true
# Prints where a build failed (file name and line) without the error text or source lines, which may quote
# private code. Usage: ruby ci/error-locations.rb <log>...
seen = []
undefined = 0
cmake = 0
ARGV.each do |log|
  next unless File.file?(log)
  File.foreach(log, encoding: 'UTF-8', invalid: :replace, undef: :replace) do |line|
    if (m = line.match(%r{([^\s:/]+\.[A-Za-z0-9+]+):(\d+)(?::\d+)?: (?:fatal )?error:}))
      seen << "#{m[1]}:#{m[2]}"
    elsif line.include?('Undefined symbols')
      undefined += 1
    elsif (m = line.match(%r{CMake Error at (?:.*/)?([^/\s:]+):(\d+)}))
      seen << "#{m[1]}:#{m[2]} (CMake)"
      cmake += 1
    elsif line.start_with?('CMake Error')
      cmake += 1
    end
  end
end
seen.uniq!
seen.first(20).each { |where| puts "  error at #{where}" }
puts "  ... #{seen.size - 20} more" if seen.size > 20
puts "  linker: #{undefined} undefined-symbol block(s)" if undefined.positive?
puts "  CMake errors: #{cmake}" if cmake.positive? && seen.none? { |s| s.end_with?('(CMake)') }
puts '  no compiler error lines recognized' if seen.empty? && undefined.zero? && cmake.zero?

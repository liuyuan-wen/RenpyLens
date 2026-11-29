# encoding: UTF-8
# Evaluated on the RGSS game thread; all game and plugin methods keep their chain.
module RenpyLensRGSS3
  @wrappers ||= {}
  @visit ||= 0
  class << self
    attr_accessor :control_address, :common_method_lines

    def control
      buffer = "\0" * 8
      @copy ||= Win32API.new('kernel32', 'RtlMoveMemory', 'pll', 'v')
      @copy.call(buffer, @control_address, 8)
      buffer.unpack('VV')
    end

    def emit(payload)
      return if control[0] == 0
      @output ||= Win32API.new('kernel32', 'OutputDebugStringA', 'p', 'v')
      @output.call('RENPYLENS_RGSS3:' + [Marshal.dump(payload)].pack('m0'))
    rescue StandardError => error
      # Observing text must never interrupt a game event.
      @output.call('RENPYLENS_RGSS3_ERROR:' + error.to_s) if @output
    end

    def visit
      @visit += 1
    end

    def wrap(klass, method, &handler)
      key = [klass, method]
      return if @wrappers[key] == klass.instance_method(method)
      original = ('renpylens_original_' + method.to_s).to_sym
      klass.send(:alias_method, original, method)
      klass.send(:define_method, method) do |*args, &block|
        if RenpyLensRGSS3.control[0] == 0
          send(original, *args, &block)
        else
          handler.call(self, original, args, block)
        end
      end
      @wrappers[key] = klass.instance_method(method)
    end

    def values(raw)
      result = {}
      raw.scan(/\\(V|N|P)\[(\d+)\]/i) do |kind, number|
        id = number.to_i
        value = case kind.upcase
        when 'V'; $game_variables[id]
        when 'N'; $game_actors[id] ? $game_actors[id].name : ''
        when 'P'; $game_party.members[id - 1] ? $game_party.members[id - 1].name : ''
        end
        result['⟦RL_' + kind.upcase + '_' + id.to_s + '⟧'] = value.to_s
      end
      result['⟦RL_G⟧'] = Vocab.currency_unit if raw =~ /\\G/i
      result
    end

    def interpreter
      $game_message.instance_variable_get(:@renpylens_interpreter)
    end

    def location(current = interpreter, callers = nil)
      return nil unless current
      result = {'map' => current.instance_variable_get(:@map_id),
       'event' => current.instance_variable_get(:@event_id),
       'command' => current.instance_variable_get(:@index),
       'depth' => current.instance_variable_get(:@depth)}
      callers ||= $game_message.instance_variable_get(:@renpylens_common_callers) || []
      result['common_calls'] = callers.map { |row| [row[:index], row[:id]] } unless callers.empty?
      result
    end

    def snapshot_value(value)
      case value
      when String, Integer, Float, TrueClass, FalseClass, NilClass; value
      when Array; value.map { |entry| snapshot_value(entry) }
      when Hash
        result = {}
        value.each { |key, entry| result[key.to_s] = snapshot_value(entry) }
        result
      else; nil
      end
    end

    def command_rows(list)
      list.map do |command|
        parameters = snapshot_value(command.parameters)
        strings = parameters.flatten.select { |value| value.is_a?(String) }
        {'code' => command.code, 'parameters' => parameters, 'values' => values(strings.join("\n"))}
      end
    end

    def frame(current, callers)
      {'commands' => command_rows(current.instance_variable_get(:@list) || []),
       'index' => current.instance_variable_get(:@index), 'location' => location(current, callers)}
    end

    def live_callers(current)
      callers = Thread.current[:renpylens_common_calls] || []
      owner = callers.last
      return [] unless owner && owner[:list].equal?(current.instance_variable_get(:@list)) &&
        current.instance_variable_get(:@depth) == owner[:depth]
      callers
    end

    def command_snapshot
      current = interpreter
      return nil unless current
      callers = $game_message.instance_variable_get(:@renpylens_common_callers) || []
      result = frame(current, callers)
      return result unless @stock_common_calls && current.send(:same_map?)
      parents = callers.each_with_index.map { |row, i| frame(row[:parent], callers[0,i]) }
      pending = (parents + [result]).flat_map { |row| common_ids(row['commands']) }.uniq
      common, remaining = {}, 4096
      pending.each do |id|
        break if common.length >= 32
        event = $data_common_events[id]
        next unless event.is_a?(RPG::CommonEvent) && event.list.is_a?(Array) && event.list.size <= remaining
        rows = command_rows(event.list)
        common[id.to_s] = rows
        remaining -= rows.size
        common_ids(rows).each { |child| pending.push(child) unless pending.include?(child) }
      end
      result.merge('parents'=>parents, 'common_events'=>common)
    rescue StandardError
      # Optional lookahead must leave the live message intact.
      result
    end

    def common_ids(rows)
      rows.select { |row| row['code'] == 117 }.map { |row| row['parameters'][0] }.
        select { |id| id.is_a?(Integer) && id > 0 }
    end

    def set_message_frame(current)
      callers = live_callers(current)
      $game_message.instance_variable_set(:@renpylens_common_callers, callers)
      $game_message.instance_variable_set(:@renpylens_location, location(current, callers))
    end

    def dialogue(window, raw, converted)
      emit('type' => 'dialogue', 'visit' => $game_message.instance_variable_get(:@renpylens_visit) || visit,
           'location' => $game_message.instance_variable_get(:@renpylens_location), 'raw' => raw,
           'text' => converted, 'speaker' => window.instance_variable_get(:@name_text).to_s,
           'values' => values(raw), 'prefetch_snapshot' => command_snapshot)
    end

    def install
      methods = common_method_lines || []
      source_sites = methods.map do |name, line|
        key = [Game_Interpreter, name.to_sym]
        method = Game_Interpreter.instance_method(name)
        method = Game_Interpreter.instance_method(:renpylens_original_command_117) if name == 'command_117' && @wrappers[key] == method
        path, line_number = method.source_location
        line_number == line ? path : nil
      end
      @stock_common_calls = !source_sites.empty? && source_sites.uniq.length == 1 && !source_sites[0].nil?
      if @stock_common_calls
        wrap(Game_Interpreter, :command_117) do |object, original, args, block|
          params = object.instance_variable_get(:@params)
          id = params && params[0]
          event = $data_common_events[id] if id.is_a?(Integer) && id > 0
          old = Thread.current[:renpylens_common_calls]
          if event.is_a?(RPG::CommonEvent) && event.list.is_a?(Array)
            call = {:parent=>object, :index=>object.instance_variable_get(:@index), :id=>id,
                    :depth=>object.instance_variable_get(:@depth)+1, :list=>event.list}
            Thread.current[:renpylens_common_calls] = live_callers(object) + [call]
          end
          begin
            object.send(original, *args, &block)
          ensure
            Thread.current[:renpylens_common_calls] = old
          end
        end
      end
      wrap(Game_Interpreter, :command_101) do |object, original, args, block|
        old = Thread.current[:renpylens_interpreter]
        Thread.current[:renpylens_interpreter] = object
        $game_message.instance_variable_set(:@renpylens_visit, visit)
        set_message_frame(object)
        begin
          object.send(original, *args, &block)
        ensure
          Thread.current[:renpylens_interpreter] = old
        end
      end
      wrap(Game_Interpreter, :command_105) do |object, original, args, block|
        old = Thread.current[:renpylens_interpreter]
        Thread.current[:renpylens_interpreter] = object
        $game_message.instance_variable_set(:@renpylens_visit, visit)
        set_message_frame(object)
        begin
          object.send(original, *args, &block)
        ensure
          Thread.current[:renpylens_interpreter] = old
        end
      end
      wrap(Game_Message, :add) do |object, original, args, block|
        object.instance_variable_set(:@renpylens_interpreter, Thread.current[:renpylens_interpreter])
        object.send(original, *args, &block)
      end
      wrap(Game_Interpreter, :setup_choices) do |object, original, args, block|
        result = object.send(original, *args, &block)
        $game_message.instance_variable_set(:@renpylens_interpreter, object)
        $game_message.instance_variable_set(:@renpylens_common_callers, live_callers(object))
        result
      end
      [[Window_Message, :process_all_text], [Window_ScrollText, :start_message]].each do |klass, method|
        wrap(klass, method) do |object, original, args, block|
          object.instance_variable_set(:@renpylens_capture, true)
          begin
            object.send(original, *args, &block)
          ensure
            object.instance_variable_set(:@renpylens_capture, false)
          end
        end
        wrap(klass, :convert_escape_characters) do |object, original, args, block|
          result = object.send(original, *args, &block)
          if object.instance_variable_get(:@renpylens_capture)
            object.instance_variable_set(:@renpylens_capture, false)
            dialogue(object, args[0].to_s, result.to_s)
          end
          result
        end
      end
      wrap(Window_ChoiceList, :start) do |object, original, args, block|
        result = object.send(original, *args, &block)
        choices = object.instance_variable_get(:@list).each_with_index.map do |choice, index|
          raw = choice[:name].to_s
          {'raw' => raw, 'index' => index, 'enabled' => choice[:enabled], 'values' => values(raw)}
        end
        object.instance_variable_set(:@renpylens_menu_visit, visit)
        emit('type' => 'choices', 'visit' => @visit, 'choices' => choices, 'location' => location)
        result
      end
      wrap(Window_ChoiceList, :call_ok_handler) do |object, original, args, block|
        emit('type' => 'menu_selected', 'visit' => object.instance_variable_get(:@renpylens_menu_visit),
             'choice_index' => object.index)
        object.send(original, *args, &block)
      end
      wrap(Window_ChoiceList, :call_cancel_handler) do |object, original, args, block|
        emit('type' => 'menu_selected', 'visit' => object.instance_variable_get(:@renpylens_menu_visit),
             'choice_index' => -1)
        object.send(original, *args, &block)
      end
      [:setup_new_game, :extract_save_contents].each do |method|
        owner = class << DataManager; self; end
        next unless owner.method_defined?(method)
        wrap(owner, method) do |object, original, args, block|
          result = object.send(original, *args, &block)
          Thread.current[:renpylens_common_calls] = nil
          $game_message.instance_variable_set(:@renpylens_common_callers, []) if $game_message
          emit('type' => 'reset', 'reason' => method == :setup_new_game ? 'start' : 'load')
          result
        end
      end
      emit('type' => 'reset')
      emit('type' => 'hook_ready')
    end
  end
end
RenpyLensRGSS3.control_address = __RENPYLENS_CONTROL__
RenpyLensRGSS3.common_method_lines = __RENPYLENS_STOCK_COMMON_LINES__
# rgss_main invokes this block again after F12. Installation is idempotent even
# when a reset reloads plugin definitions over our previous aliases.
# RGSS defines rgss_main inside GameMain, after the initial RGSSEval. Remove
# this temporary trace on the first script line once that method exists.
set_trace_func proc { |event, file, line, id, binding, klass|
  if Object.private_method_defined?(:rgss_main)
    set_trace_func(nil)
    owner = Object.instance_method(:rgss_main).owner
    owner.module_eval do
      alias_method :renpylens_rgss_main, :rgss_main
      define_method(:rgss_main) do |&block|
        renpylens_rgss_main do
          RenpyLensRGSS3.install
          block.call
        end
      end
      private :rgss_main
    end
  end
}

# encoding: UTF-8
# Keep game-owned bitmaps intact. Only native Window/Sprite display bindings
# point at private render copies; Ruby getters still return the original.
module RenpyLensPresentation
  @slots ||= {}
  @bindings ||= {}
  @serial ||= 0
  @version ||= 0
  @enabled = false unless defined?(@enabled)
  @busy = false
  class << self
    def isolated
      previous = @busy
      @busy = true
      yield
    ensure
      @busy = previous
    end

    def copy_arg(value)
      return copy_font(value) if value.is_a?(Font)
      [Rect, Color, Tone, String].any? { |type| value.is_a?(type) } ? value.clone : value
    end

    def copy_font(font)
      # RGSS Font#clone retains its Bitmap owner. A new native Font keeps the
      # journal independent when a render copy or a cached source is disposed.
      result = Font.new(copy_arg(font.name),font.size)
      [:bold,:italic,:shadow,:outline,:color,:out_color].each do |key|
        result.send((key.to_s+'=').to_sym,copy_arg(font.send(key)))
      end
      result
    end

    def copy_bitmap(bitmap)
      image = Bitmap.new(bitmap.width,bitmap.height)
      image.blt(0,0,bitmap,bitmap.rect)
      image.font = copy_font(bitmap.font)
      image
    end

    def slot(bitmap)
      @slots[bitmap.object_id] ||= {
        :bitmap => bitmap, :base => isolated { copy_bitmap(bitmap) }, :ops => [],
        :revision => 0, :mirror => nil, :translations => {}, :units => []}
    end

    def release(entry)
      [:base, :mirror].each do |key|
        image = entry[key]
        image.dispose if image && !image.disposed?
      end
      entry[:ops].each do |op|
        source = op[:source]
        source.dispose if source && !source.disposed?
        release(op[:journal]) if op[:journal]
      end
    end

    def capture(entry)
      {:base => copy_bitmap(entry[:base]), :mirror => nil, :ops => entry[:ops].map do |op|
        item = op.merge(:args => op[:args].map { |arg| copy_arg(arg) }, :font => copy_font(op[:font]))
        if op[:source]
          index = op[:method] == :blt ? 2 : 1
          item[:source] = copy_bitmap(op[:source])
          item[:args][index] = item[:source]
          item[:journal] = capture(op[:journal]) if op[:journal]
        end
        item
      end}
    end

    def unbind(bitmap)
      @bindings.delete_if do |id,binding|
        owner,kind,original,applied = binding
        next false unless original.equal?(bitmap)
        if !owner.disposed? && native_bitmap(owner,kind).equal?(applied)
          set_native(owner,kind,original.disposed? ? nil : original)
        end
        true
      end
    end

    def mutate(bitmap, method, original, args, block)
      return bitmap.send(original, *args, &block) if @busy
      if method == :dispose
        entry = @slots.delete(bitmap.object_id)
        unbind(bitmap) if entry
        @dirty = true
        result = bitmap.send(original, *args, &block)
        isolated { release(entry) } if entry
        return result
      end
      entry = @slots[bitmap.object_id]
      index = method == :blt ? 2 : 1
      blit = [:blt, :stretch_blt].include?(method)
      source_entry = blit ? @slots[args[index].object_id] : nil
      # Ordinary sprite artwork needs no journal until it contains native text.
      return bitmap.send(original,*args,&block) unless entry || method == :draw_text || source_entry
      entry ||= slot(bitmap)
      font = copy_font(bitmap.font)
      captured = args.map { |value| copy_arg(value) }
      # Blits capture their pixels at drawing time, as the native API does.
      # Retain the source journal as well when a plugin uses a text bitmap.
      if blit
        source = args[index]
        captured[index] = isolated { copy_bitmap(source) }
        journal = isolated { capture(source_entry) } if source_entry
      end
      result = bitmap.send(original, *args, &block)
      if method == :clear
        unbind(bitmap)
        isolated { release(entry) }
        entry[:base] = isolated { copy_bitmap(bitmap) }
        entry[:mirror] = nil
        entry[:ops] = []
      else
        @serial += 1
        command = @command if @command && @command[:bitmap].equal?(bitmap)
        entry[:ops] << {:id => @serial, :method => method, :args => captured, :font => font,
                       :source => blit ? captured[index] : nil, :journal => journal, :command => command}
      end
      entry[:revision] += 1
      entry[:translations] = {}
      @dirty = true
      result
    end

    def rectangle(op)
      args = op[:args]
      args[0].is_a?(Rect) ? args[0] : Rect.new(*args[0,4])
    end

    def text(op)
      args = op[:args]
      args[args[0].is_a?(Rect) ? 1 : 4].to_s
    end

    def active_draws(entry)
      result = []
      entry[:ops].each do |op|
        if op[:method] == :draw_text
          result << op unless text(op).empty?
        elsif [:clear_rect, :fill_rect, :gradient_fill_rect].include?(op[:method])
          area = rectangle(op)
          result.delete_if do |draw|
            box = rectangle(draw)
            area.x <= box.x && area.y <= box.y &&
              area.x + area.width >= box.x + box.width && area.y + area.height >= box.y + box.height
          end
        end
      end
      result
    end

    def command_draw(owner, index)
      previous = @command
      same_slot = previous && previous[:owner] == owner.object_id && previous[:index] == index
      if !same_slot && index.is_a?(Integer) && owner.respond_to?(:item_rect_for_text,true) && owner.contents
        bounds = owner.send(:item_rect_for_text,index)
        @command_epoch = (@command_epoch || 0) + 1
        @command = {:bitmap => owner.contents, :owner => owner.object_id, :index => index,
          :window => owner.class.name, :bounds => bounds.clone, :epoch => @command_epoch,
          :role => defined?(Window_ChoiceList) && owner.is_a?(Window_ChoiceList) ? 'choice' : 'interface'}
      end
      yield
    ensure
      @command = previous
    end

    def describe_interface(entry, draws, prefix)
      grouped = draws.group_by { |op| op[:command] }
      per_slot = grouped.keys.compact.group_by { |command| [command[:owner],command[:index]] }
      draws.reject { |op| text(op).strip.empty? }.each_with_object([]) do |op, units|
        command = op[:command]
        if command
          group = grouped.delete(command)
          next unless group
          next if per_slot[[command[:owner],command[:index]]].length != 1
          # Rich choices with an independently painted icon require their own
          # layout contract. A plain choice keeps exactly one unit per row.
          next if entry[:ops].any? { |item| item[:command].equal?(command) && item[:method] != :draw_text }
          source = group.map { |draw| text(draw) }.join
          units << {:id => prefix + 'command/' + command[:owner].to_s + '/' + command[:index].to_s,
                    :source => source, :draws => group, :role => command[:role], :command => command}
        else
          units << {:id => prefix + op[:id].to_s, :source => text(op), :draws => [op], :role => 'interface'}
        end
      end
    end

    def describe(entry, dialogue, prefix = '')
      draws = active_draws(entry)
      if dialogue && !draws.empty?
        lines = []
        draws.each do |op|
          y = rectangle(op).y
          lines << [y, ''] if lines.empty? || lines[-1][0] != y
          lines[-1][1] += text(op)
        end
        result = [{:id => prefix + 'message',
          :source => lines.map { |line| line[1] }.join("\n"), :draws => draws, :role => 'dialogue'}]
      else
        result = describe_interface(entry,draws,prefix)
      end
      entry[:units] = result
      entry[:ops].each do |op|
        result += describe(op[:journal],false,prefix+op[:id].to_s+'/') if op[:journal]
      end
      result
    end

    def native_bitmap(owner, kind)
      owner.send(kind == :contents ? :renpylens_native_contents : :renpylens_native_bitmap)
    end

    def set_native(owner, kind, bitmap)
      if kind == :contents
        owner.send(:renpylens_native_contents=,bitmap)
      else
        owner.send(:renpylens_native_bitmap=,bitmap)
      end
    end

    def restore_bindings
      @bindings.each_value do |binding|
        owner, kind, original, applied = binding
        next if owner.disposed?
        if native_bitmap(owner,kind).equal?(applied)
          set_native(owner,kind,original && !original.disposed? ? original : nil)
        end
      end
      @bindings = {}
    end

    def original_bitmap(owner, kind, value)
      binding = @bindings[owner.object_id]
      binding && binding[1] == kind && binding[3].equal?(value) ? binding[2] : value
    end

    def collect
      visible = {}
      [Window, Sprite].each do |klass|
        ObjectSpace.each_object(klass) do |owner|
          next if owner.disposed? || !owner.visible
          next if [:Window_NameEdit,:Window_NameInput,:Window_NumberInput].any? do |name|
            Object.const_defined?(name) && owner.is_a?(Object.const_get(name))
          end
          kind = klass == Window ? :contents : :bitmap
          next if kind == :contents ? owner.openness == 0 || owner.contents_opacity == 0 : owner.opacity == 0
          viewport = owner.viewport
          next if viewport && ((viewport.respond_to?(:disposed?) && viewport.disposed?) || !viewport.visible)
          bitmap = original_bitmap(owner,kind,native_bitmap(owner,kind))
          next unless bitmap && !bitmap.disposed? && @slots[bitmap.object_id]
          entry = @slots[bitmap.object_id]
          value = visible[bitmap.object_id] ||= {:entry => entry, :owners => [], :dialogue => false}
          value[:owners] << [owner,kind]
          value[:dialogue] ||= defined?(Window_Message) && owner.is_a?(Window_Message) ||
                              defined?(Window_ScrollText) && owner.is_a?(Window_ScrollText)
        end
      end
      visible
    end

    def snapshot
      @visible = collect
      units = []
      @visible.each_value do |value|
        entry = value[:entry]
        value[:units] = describe(entry, value[:dialogue],entry[:bitmap].object_id.to_s+'/')
        value[:units].each do |unit|
          row = {'id' => unit[:id], 'source' => unit[:source],
                 'revision' => entry[:revision], 'role' => unit[:role]}
          if command = unit[:command]
            owner = value[:owners].find { |pair| pair[0].object_id == command[:owner] }
            next unless owner
            if unit[:role] == 'choice'
              row['choice_index'] = command[:index]
              row['menu_visit'] = owner[0].instance_variable_get(:@renpylens_menu_visit)
            else
              row['purpose'] = 'button_label'
              row['context_key'] = [command[:window],command[:index]].join('/')
            end
          end
          fonts = unit[:draws].map { |draw| draw[:font] }
          if !fonts.empty?
            faces = fonts.map { |font|
              family = Array(font.name).find { |name| Font.exist?(name) }
              next unless family
              style = [font.bold ? 'Bold' : nil, font.italic ? 'Italic' : nil].compact.join(' ')
              {'id' => ['rgss3',family,style].join(':'), 'family' => family, 'style' => style}
            }.uniq
            row['typography'] = {'font' => faces[0]} if faces.length == 1 && faces[0]
          end
          units << row
        end
      end
      units.sort_by! { |unit| unit['id'] }
      signature = Marshal.dump(units)
      if signature != @signature
        @signature = signature
        @version += 1
        RenpyLensRGSS3.emit('type' => 'presentation_snapshot', 'version' => @version, 'units' => units)
      end
      units
    end

    def font_for(image, font, update)
      image.font = copy_font(font)
      fonts = update['fallback_fonts'] || []
      if update['font_adapted'] && !fonts.empty? && fonts[0]['path'] && !Font.exist?(fonts[0]['family'])
        path = fonts[0]['path']
        @registered_fonts ||= {}
        unless @registered_fonts.key?(path)
          @register_font ||= Win32API.new('gdi32','AddFontResourceExW','pll','l')
          wide = (path+"\0").encode('UTF-16LE')
          @registered_fonts[path] = @register_font.call(wide,0x10,0) > 0 ? wide : nil
        end
      end
      image.font.name = fonts.map { |value| value['family'] } unless fonts.empty?
    end

    def render_message(image, unit, update)
      draws = unit[:draws]
      first = rectangle(draws[0])
      left, x, y = first.x, first.x, first.y
      line_height = first.height
      chars = update['translation'].each_char.to_a
      total = draws.inject(0) { |sum,op| sum + text(op).length }
      position, used = 0, 0
      draws.each do |op|
        font_for(image,op[:font],update)
        used += text(op).length
        ending = chars.size * used / [1,total].max
        chars[position...ending].each do |char|
          width = image.text_size(char).width
          if char == "\n" || x + width > image.width
            x = left
            y += line_height
            next if char == "\n"
          end
          image.draw_text(x,y,[width*2,4].max,line_height,char)
          x += width
        end
        position = ending
      end
    end

    def render_image(entry, translations)
        image = copy_bitmap(entry[:base])
        replacing, skip = {}, {}
        entry[:units].each do |unit|
          update = translations[unit[:id]]
          next unless update
          replacing[unit[:draws][0][:id]] = [unit,update]
          unit[:draws].each { |op| skip[op[:id]] = true }
        end
        entry[:ops].each do |op|
          replacement = replacing[op[:id]]
          if replacement
            unit, update = replacement
            if unit[:role] == 'dialogue'
              render_message(image,unit,update)
            elsif unit[:command] && unit[:draws].length > 1
              font_for(image,op[:font],update)
              image.draw_text(unit[:command][:bounds],update['translation'].gsub(/\r\n|[\r\n]/,' '))
            else
              args = op[:args].dup
              args[args[0].is_a?(Rect) ? 1 : 4] = update['translation']
              font_for(image,op[:font],update)
              image.draw_text(*args)
            end
          elsif !skip[op[:id]]
            image.font = copy_font(op[:font])
            if op[:journal]
              source = render_image(op[:journal],translations)
              args = op[:args].dup
              args[op[:method] == :blt ? 2 : 1] = source
              image.send(op[:method],*args)
              source.dispose
            else
              image.send(op[:method],*op[:args])
            end
          end
        end
        image
    end

    def render(entry)
      isolated do
        old = entry[:mirror]
        image = render_image(entry,entry[:translations])
        entry[:mirror] = image
        @visible[entry[:bitmap].object_id][:owners].each do |owner,kind|
          set_native(owner,kind,image)
          @bindings[owner.object_id] = [owner,kind,entry[:bitmap],image]
        end
        old.dispose if old && !old.disposed?
      end
    end

    def refresh
      snapshot
      # A redraw invalidates the corresponding source revision. Bind original
      # images until a translation of that new revision has arrived.
      restore_bindings
      @visible.each_value do |value|
        entry = value[:entry]
        render(entry) unless entry[:translations].empty?
      end
      @dirty = false
    end

    def clear
      restore_bindings
      isolated do
        @slots.each_value do |entry|
          entry[:translations] = {}
          entry[:mirror].dispose if entry[:mirror] && !entry[:mirror].disposed?
          entry[:mirror] = nil
        end
      end
      @signature = nil
    end

    def command(message)
      failure = ''
      applied = [] if message['action'] == 'apply'
      begin
        case message['action']
        when 'mode'
          clear if message['mode'] == 'overlay'
          @enabled = message['mode'] == 'embedded'
          @signature = nil
          refresh if @enabled
        when 'snapshot'
          @signature = nil
          snapshot
        when 'clear'
          clear
          refresh if @enabled
        when 'invalidate_ui'
          snapshot
          @visible.each_value do |value|
            value[:units].each do |unit|
              value[:entry][:translations].delete(unit[:id]) if unit[:role] == 'interface'
            end
          end
          refresh if @enabled
        when 'apply'
          if @enabled
            snapshot
            (message['units'] || []).each do |update|
              @visible.each_value do |value|
                entry = value[:entry]
                next unless entry[:revision] == update['revision']
                unit = value[:units].find { |item| item[:id] == update['id'] && item[:source] == update['source'] }
                if unit
                  entry[:translations][unit[:id]] = update
                  applied << unit[:id]
                end
              end
            end
            refresh
          end
        else
          raise 'Unknown presentation command'
        end
      rescue StandardError => error
        failure = error.to_s
        applied.clear if applied
      end
      result = {'type' => 'presentation_result','request_id' => message['request_id'],
        'mode' => @enabled ? 'embedded' : 'overlay', 'error' => failure}
      result['applied_unit_ids'] = applied if applied
      RenpyLensRGSS3.emit(result)
    end

    def close
      clear
      @enabled = false
      isolated { @slots.each_value { |entry| release(entry) } }
      @slots = {}
      if @registered_fonts
        @remove_font ||= Win32API.new('gdi32','RemoveFontResourceExW','pll','l')
        @registered_fonts.each_value { |wide| @remove_font.call(wide,0x10,0) if wide }
        @registered_fonts.clear
      end
    end

    def poll
      raw = "\0" * 8
      @copy ||= Win32API.new('kernel32','RtlMoveMemory','pll','v')
      @copy.call(raw,RenpyLensRGSS3.control_address+8,8)
      address, length = raw.unpack('VV')
      if address != 0
        code = "\0" * length
        @copy.call(code,address,length)
        @write ||= Win32API.new('kernel32','RtlMoveMemory','lpl','v')
        begin
          eval(code.force_encoding('UTF-8'),TOPLEVEL_BINDING,'RenpyLens/display')
        ensure
          @write.call(RenpyLensRGSS3.control_address+8,"\0"*8,8)
        end
      end
      refresh if @enabled && (@dirty || Graphics.frame_count % 15 == 0)
    end

    def install
      close
      @command_wrappers ||= {}
      [:Window_Command,:Window_ChoiceList].each do |name|
        next unless Object.const_defined?(name)
        klass = Object.const_get(name)
        method = :draw_item
        next unless klass.method_defined?(method) || klass.private_method_defined?(method)
        original = klass.instance_method(method)
        next if original.owner != klass || @command_wrappers[klass] == original
        visibility = if klass.private_method_defined?(method)
          :private
        elsif klass.protected_method_defined?(method)
          :protected
        else
          :public
        end
        klass.send(:define_method,method) do |index|
          draw = original.bind(self)
          if RenpyLensRGSS3.control[0] == 0
            draw.call(index)
          else
            RenpyLensPresentation.command_draw(self,index) { draw.call(index) }
          end
        end
        klass.send(visibility,method)
        @command_wrappers[klass] = klass.instance_method(method)
      end
      [:draw_text,:clear,:clear_rect,:fill_rect,:gradient_fill_rect,:blt,:stretch_blt,
       :hue_change,:blur,:radial_blur,:dispose].each do |method|
        next unless Bitmap.method_defined?(method)
        RenpyLensRGSS3.wrap(Bitmap,method) do |bitmap,original,args,block|
          RenpyLensPresentation.mutate(bitmap,method,original,args,block)
        end
      end
      [[Window,:contents],[Sprite,:bitmap]].each do |klass,kind|
        name = kind == :contents ? :renpylens_native_contents : :renpylens_native_bitmap
        unless klass.method_defined?(name)
          klass.send(:alias_method,name,kind)
          klass.send(:alias_method,(name.to_s+'=').to_sym,(kind.to_s+'=').to_sym)
        end
        RenpyLensRGSS3.wrap(klass,kind) do |owner,original,args,block|
          RenpyLensPresentation.original_bitmap(owner,kind,owner.send(original,*args,&block))
        end
      end
      RenpyLensRGSS3.wrap(class << Graphics; self; end,:update) do |owner,original,args,block|
        RenpyLensPresentation.poll
        owner.send(original,*args,&block)
      end
      RenpyLensRGSS3.emit('type' => 'presentation_ready')
    end
  end
end

module RenpyLensRGSS3
  class << self
    unless method_defined?(:presentation_original_install)
      alias_method :presentation_original_install,:install
      def install
        presentation_original_install
        RenpyLensPresentation.install
      end
    end
  end
end

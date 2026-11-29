"""Screen OCR domain objects; importing this package never imports Qt or inference runtimes."""
from dataclasses import asdict, dataclass


from renpylens_sdk.ocr import OcrBlock, OcrError


def ordered_blocks(blocks, *, merge=True, direction="auto", distance=.65, join_words=True):
    """Group lines within a column, preserving unrelated columns and vertical text."""
    def vertical(block):
        x,y,r,b = block.rect
        return direction == "vertical" or (direction == "auto" and b-y > (r-x)*1.8 and len(block.source.strip()) > 1)

    if join_words:
        vertical_lines, horizontal = [], []
        for block in sorted(blocks,key=lambda b:(-b.rect[0],b.rect[1])):
            if not vertical(block):
                horizontal.append(block)
                continue
            x,y,r,bottom = block.rect
            previous = None
            for line in reversed(vertical_lines):
                a,t,c,d = line.rect
                width = max(r-x,c-a)
                if (abs((a+c-x-r)/2) <= width*.35 and
                        -.15*width <= y-d <= width*1.25):
                    previous = line
                    break
            if previous is None:
                vertical_lines.append(block)
            else:
                a,t,c,d = previous.rect
                previous.source += block.source
                previous.polygon = [[min(a,x),min(t,y)],[max(c,r),min(t,y)],
                                    [max(c,r),max(d,bottom)],[min(a,x),max(d,bottom)]]
                if block.confidence is not None:
                    previous.confidence = min(previous.confidence,block.confidence) if previous.confidence is not None else block.confidence
        blocks = horizontal + vertical_lines

    # Some detectors return individual Latin words. Join a baseline before
    # combining lines, otherwise its first word can absorb the next paragraph.
    baselines = []
    for block in sorted(blocks,key=lambda b:(b.rect[1],b.rect[0])):
        if not block.source.strip():
            continue
        x,y,r,bottom = block.rect
        row = None
        if join_words and not vertical(block):
            for candidate in reversed(baselines):
                line = candidate[0]
                a,t,c,d = line.rect
                height = max(bottom-y,d-t)
                if not vertical(line) and abs((t+d-y-bottom)/2) <= height*.35:
                    row = candidate
                    break
        if row is None:
            baselines.append([block])
        else:
            row.append(block)
    lines = []
    for row in baselines:
        previous = None
        tail = None
        for block in sorted(row,key=lambda b:b.rect[0]):
            x,y,r,bottom = block.rect
            adjacent = False
            if previous is not None:
                a,t,c,d = previous.rect
                height = max(bottom-y,d-t)
                gap = x-c
                adjacent = 0 <= gap <= height*1.25
                if gap < 0:
                    # Detector expansion may overlap adjacent words. Compare
                    # with the last word, not the accumulated line, so broad
                    # duplicate/contained boxes cannot concatenate text.
                    left,top,right,low = tail
                    overlap = right-x
                    adjacent = (left < x and right < r and
                        overlap <= min(right-left,r-x)*.3 and
                        min(low,bottom)-max(top,y) >= min(low-top,bottom-y)*.7)
            if (join_words and previous is not None and not vertical(block) and not vertical(previous)
                    and adjacent):
                previous.source += ' ' + block.source
                if block.confidence is not None:
                    previous.confidence = min(previous.confidence,block.confidence) if previous.confidence is not None else block.confidence
                previous.polygon = [[a,min(t,y)],[max(c,r),min(t,y)],
                                    [max(c,r),max(d,bottom)],[a,max(d,bottom)]]
            else:
                lines.append(block)
                previous = block
            tail = (x,y,r,bottom)
    groups = []
    line_heights = {}
    vertical_groups = set()
    for block in sorted(lines, key=lambda b: (b.rect[1], b.rect[0])):
        if not block.source.strip():
            continue
        x, y, r, bottom = block.rect
        is_vertical = vertical(block)
        previous = None
        if merge and is_vertical:
            for candidate in reversed(groups):
                a,t,c,d = candidate.rect
                width = max(r-x,c-a)
                if (id(candidate) in vertical_groups and 0 <= x-c <= width*distance
                        and abs(t-y) <= max(width,8)*.75
                        and min(d,bottom)-max(t,y) >= min(d-t,bottom-y)*.6):
                    candidate.source = block.source+'\n'+candidate.source
                    candidate.polygon = [[a,min(t,y)],[r,min(t,y)],[r,max(d,bottom)],[a,max(d,bottom)]]
                    if block.confidence is not None:
                        candidate.confidence = min(candidate.confidence,block.confidence) if candidate.confidence is not None else block.confidence
                    previous = candidate
                    break
            if previous is not None:
                continue
        if merge and not is_vertical:
            for candidate in reversed(groups):
                a, t, c, d = candidate.rect
                h = line_heights[id(candidate)]
                # Only equally aligned neighboring lines form one paragraph.
                if (id(candidate) not in vertical_groups and 0 <= y-d <= max(bottom-y, h)*distance
                        and abs(a-x) <= max(bottom-y, 8)*.75
                        and min(c,r)-max(a,x) >= min(c-a,r-x)*.6):
                    previous = candidate
                    break
        if previous is None:
            groups.append(block)
            line_heights[id(block)] = bottom-y
            if is_vertical:
                vertical_groups.add(id(block))
        else:
            a,t,c,d = previous.rect
            previous.source += '\n' + block.source
            if block.confidence is not None:
                previous.confidence = min(previous.confidence,block.confidence) if previous.confidence is not None else block.confidence
            previous.polygon = [[min(a,x),t],[max(c,r),t],[max(c,r),bottom],[min(a,x),bottom]]
            line_heights[id(previous)] = bottom-y
    # Vertical columns read right-to-left; horizontal columns read left-to-right.
    if groups and len(vertical_groups) > len(groups)/2:
        groups.sort(key=lambda b: (-b.rect[0], b.rect[1]))
    else:
        columns = []
        for block in sorted(groups,key=lambda b:b.rect[0]):
            column = next((rows for rows in columns if abs(rows[0].rect[0]-block.rect[0]) <=
                           max(8,line_heights[id(block)]*.75)),None)
            if column is None:
                columns.append([block])
            else:
                column.append(block)
        groups = [block for column in columns for block in sorted(column,key=lambda b:(b.rect[1],b.rect[0]))]
    for index, block in enumerate(groups):
        block.id, block.order = str(index), index
    return groups

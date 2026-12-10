; zx0_6809_standard.asm - ZX0 decompressor for M6809
; Written for the LWTOOLS assembler, http://www.lwtools.ca/.
;
; Copyright (c) 2021 Doug Masten
; ZX0 compression (c) 2021 Einar Saukas, https://github.com/einar-saukas/ZX0
;
; This software is provided 'as-is', without any express or implied
; warranty. In no event will the authors be held liable for any damages
; arising from the use of this software.
;
; Permission is granted to anyone to use this software for any purpose,
; including commercial applications, and to alter it and redistribute it
; freely, subject to the following restrictions:
;
; 1. The origin of this software must not be misrepresented; you must not
;    claim that you wrote the original software. If you use this software
;    in a product, an acknowledgment in the product documentation would be
;    appreciated but is not required.
; 2. Altered source versions must be plainly marked as such, and must not be
;    misrepresented as being the original software.
; 3. This notice may not be removed or altered from any source distribution.

ZX0_VAR1           equ BOOT_LZ_FLAGS
ZX0_VAR2           equ BOOT_FILL_END

;------------------------------------------------------------------------------
; Function    : zx0_decompress
; Entry       : Reg X = start of compressed data
;             : Reg U = start of decompression buffer
; Exit        : Reg X = end of compressed data + 1
;             : Reg U = end of decompression buffer + 1
; Destroys    : Regs D, Y
;------------------------------------------------------------------------------
zx0_decompress
zx0_bit            equ ZX0_VAR1
zx0_offset         equ ZX0_VAR2

                   ldd #$80ff
                   sta zx0_bit          ; init bit stream
                   sex                  ; reg A = $FF
                   std zx0_offset       ; init offset = -1

zx0_literals       bsr zx0_elias         ; obtain length
                   bsr zx0_copy_bytes    ; copy literals
                   bcs zx0_new_offset    ; branch if next block is new-offset

                   bsr zx0_elias         ; obtain length
zx0_copy           equ *
                   pshs x                ; save reg X
                   tfr d,y               ; save length
                   ldd zx0_offset        ; calculate offset address
                   leax d,u              ; from stored value
                   tfr y,d               ; restore length
                   bsr zx0_copy_bytes    ; copy match
                   puls x                ; restore reg X
                   bcc zx0_literals      ; branch if next block is literals

zx0_new_offset     bsr zx0_elias         ; obtain offset MSB
                   negb                  ; adjust for negative offset (set carry for RORA below)
                   beq zx0_eof           ; eof? (length = 256) if so exit
                   rorb                  ; rotate MSB position (bit 7 is set)
                   stb zx0_offset        ; preserve new MSB offset
                   ldb ,x+               ; obtain LSB offset
                   rorb                  ; last offset bit becomes first length bit
                   stb zx0_offset+1      ; preserve new LSB offset
                   ldb #1                ; set elias = 1 (Reg A is already 0)
                   bsr zx0_elias_bt      ; get length but skip first bit
                   addd #1               ; length = length + 1
                   bra zx0_copy          ; copy new offset match

zx0_elias          ldd #1                ; set elias = 1
                   bra zx0_elias_start   ; goto start of elias gamma coding

zx0_elias_loop     lsl zx0_bit           ; get next bit
                   rolb                  ; rotate elias value
                   rola                  ;   "     "     "
zx0_elias_start    lsl zx0_bit           ; get next bit
                   bne zx0_elias_bt      ; branch if bit stream is not empty
                   pshs a                ; save reg A
                   lda ,x+               ; load another 8-bits
                   rola                  ; get next bit
                   sta zx0_bit           ; save bit stream
                   puls a                ; restore reg A
zx0_elias_bt       bcc zx0_elias_loop    ; loop until done
zx0_eof            rts                   ; return

zx0_copy_long      tfr d,y               ; setup 16-bit loop counter
zx0_long_loop      ldb ,x+               ; copy byte
                   stb ,u+               ;  "    "
                   leay -1,y             ; decrement loop counter
                   bne zx0_long_loop     ; loop until done
                   bra zx0_copy_done

zx0_copy_bytes     tsta                  ; length > 255?
                   bne zx0_copy_long     ; yes, branch
zx0_short_loop     lda ,x+               ; copy byte
                   sta ,u+               ;  "    "
                   decb                  ; decrement loop counter
                   bne zx0_short_loop    ; loop until done
zx0_copy_done      lsl zx0_bit           ; get next bit
                   rts

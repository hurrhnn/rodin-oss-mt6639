#!/usr/bin/env python3
import subprocess
import re
import sys
import os

class bcolors:
    """터미널 출력에 색상을 주기 위한 클래스"""
    HEADER = '\033[95m'
    OKBLUE = '\033[94m'
    OKCYAN = '\033[96m'
    OKGREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'

def fix_prototypes_in_files(errors_by_file: dict) -> bool:
    """
    주어진 파일 목록과 함수 목록에 대해 static 키워드를 추가합니다.
    :param errors_by_file: { 'filepath': {'func1', 'func2'}, ... } 형태의 딕셔너리
    :return: 모든 수정 성공 여부
    """
    all_success = True
    for target_file, function_names_set in errors_by_file.items():
        print(f"{bcolors.OKCYAN}-> 파일 수정 중: {target_file} ({len(function_names_set)}개 함수){bcolors.ENDC}")
        try:
            with open(target_file, 'r', encoding='utf-8') as f:
                lines = f.readlines()

            new_lines = []
            # 수정해야 할 함수 목록의 복사본을 만들어 처리된 함수를 제거해 나감
            functions_to_fix = set(function_names_set)

            for line in lines:
                stripped_line = line.strip()
                
                # 수정할 함수를 찾았는지 여부
                found_func_to_fix = None

                # 라인에 '('가 있고 ';'로 끝나지 않으면 함수 정의일 가능성이 있음
                if '(' in stripped_line and not stripped_line.endswith(';'):
                    for func_name in functions_to_fix:
                        # 단어 단위로 정확히 일치하는 함수 이름을 찾음 (예: scan이 scan_done의 일부로 인식되는 것 방지)
                        if re.search(r'\b' + re.escape(func_name) + r'\b', stripped_line):
                            found_func_to_fix = func_name
                            break
                
                if found_func_to_fix:
                    # 함수 정의가 맞는지 추가 확인 (static/extern/제어문 등이 아닌 경우)
                    if not (stripped_line.startswith('static') or
                            stripped_line.startswith('extern') or
                            stripped_line.startswith(('if', 'while', 'for', 'switch'))):
                        
                        print(f"{bcolors.WARNING}  -> 수정 대상: {found_func_to_fix}{bcolors.ENDC}")
                        indentation = line[:len(line) - len(line.lstrip())]
                        new_lines.append(f"{indentation}static {line.lstrip()}")
                        functions_to_fix.remove(found_func_to_fix) # 처리된 함수는 목록에서 제거
                        continue # 라인 수정을 완료했으므로 다음 라인으로 넘어감

                # 수정 대상이 아니면 원본 라인을 그대로 추가
                new_lines.append(line)

            if functions_to_fix: # 목록에 함수가 남아있다면, 파일에서 해당 정의를 찾지 못한 것
                print(f"{bcolors.FAIL}  -> 경고: {target_file} 파일에서 다음 함수의 정의를 찾지 못했습니다: {', '.join(functions_to_fix)}{bcolors.ENDC}")
                all_success = False

            # 수정된 내용으로 파일 다시 쓰기
            with open(target_file, 'w', encoding='utf-8') as f:
                f.writelines(new_lines)
            
            print(f"{bcolors.OKGREEN}  -> {target_file} 파일 수정 완료.{bcolors.ENDC}")

        except FileNotFoundError:
            print(f"{bcolors.FAIL}  -> 오류: {target_file} 파일을 찾을 수 없습니다.{bcolors.ENDC}")
            all_success = False
        except Exception as e:
            print(f"{bcolors.FAIL}  -> {target_file} 파일 처리 중 예외 발생: {e}{bcolors.ENDC}")
            all_success = False

    return all_success


def run_build():
    """빌드 명령을 실행하고 출력을 파싱하여 오류를 수정합니다."""
    build_command = [
        "make",
        "-f",
        "Makefile.x86",
        "MTK_COMBO_CHIP=MT6639",
        "hif=pcie"
    ]
    # 오류 패턴: error: no previous prototype for ‘<function_name>’
    prototype_error_pattern = re.compile(r"error: no previous prototype for ‘([^’]+)’")
    # 컴파일 대상 파일(.o)을 찾는 패턴
    cc_pattern = re.compile(r"^\s*CC\s*\[M\]\s*([\w/.-]+\.o)")
    
    attempt = 1
    max_attempts = 20 # 한 번에 여러 개를 수정하므로 최대 시도 횟수를 줄임

    while attempt <= max_attempts:
        print(f"\n{bcolors.BOLD}{bcolors.HEADER}===== 빌드 시도 #{attempt} ====={bcolors.ENDC}")
        print(f"{bcolors.OKBLUE}실행 명령: {' '.join(build_command)}{bcolors.ENDC}")
        
        try:
            process = subprocess.Popen(
                build_command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace'
            )
            
            # 빌드가 끝날 때까지 기다리고 전체 출력을 가져옴
            stdout, _ = process.communicate()
            sys.stdout.write(stdout) # 사용자에게 전체 빌드 로그를 보여줌

            # 전체 로그에서 오류를 모두 찾음
            errors_found = {}
            current_c_file = None
            for line in stdout.splitlines():
                cc_match = cc_pattern.search(line)
                if cc_match:
                    # .o 파일 경로를 .c 파일 경로로 변환
                    current_c_file = cc_match.group(1)[:-2] + ".c"

                proto_match = prototype_error_pattern.search(line)
                if proto_match and current_c_file:
                    function_name = proto_match.group(1)
                    if current_c_file not in errors_found:
                        errors_found[current_c_file] = set() # 중복 방지를 위해 set 사용
                    errors_found[current_c_file].add(function_name)
            
            # 발견된 오류가 있는지 확인
            if not errors_found:
                if process.returncode == 0:
                    print(f"\n{bcolors.OKGREEN}{bcolors.BOLD}빌드에 성공했습니다! 모든 프로토타입 문제가 해결되었습니다.{bcolors.ENDC}")
                    break # 성공, 루프 종료
                else:
                    print(f"\n{bcolors.FAIL}빌드가 다른 오류로 인해 실패했습니다 (종료 코드: {process.returncode}). 스크립트를 종료합니다.{bcolors.ENDC}")
                    break # 다른 오류, 루프 종료
            else:
                # 프로토타입 오류 수정 시작
                total_errors = sum(len(v) for v in errors_found.values())
                print(f"\n{bcolors.FAIL}프로토타입 오류 {total_errors}개 감지! 수정을 시작합니다...{bcolors.ENDC}")
                if fix_prototypes_in_files(errors_found):
                    attempt += 1 # 수정 성공, 다음 빌드 시도
                else:
                    print(f"{bcolors.FAIL}치명적 오류: 자동 수정에 실패했습니다. 스크립트를 종료합니다.{bcolors.ENDC}")
                    break # 수정 실패, 루프 종료

        except FileNotFoundError:
            print(f"{bcolors.FAIL}'make' 명령을 찾을 수 없습니다. PATH 환경변수를 확인해주세요.{bcolors.ENDC}")
            break
        except Exception as e:
            print(f"{bcolors.FAIL}스크립트 실행 중 예외 발생: {e}{bcolors.ENDC}")
            break
            
    if attempt > max_attempts:
        print(f"{bcolors.FAIL}최대 시도 횟수({max_attempts})를 초과했습니다. 해결되지 않은 문제가 있을 수 있습니다.{bcolors.ENDC}")


if __name__ == "__main__":
    run_build()



# SPDX-FileCopyrightText: 2026 Riichi828
# SPDX-License-Identifier: BSD-3-Clause

from glob import glob
import os

from setuptools import find_packages, setup

package_name = 'mood_broker'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'),
            glob('launch/*.launch.py')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Riichi828',
    maintainer_email='s25c1121px@chibatech.ac.jp',
    description='ROS 2 middleware node that regulates robot velocity based on mood and fatigue.',
    license='BSD-3-Clause',
    entry_points={
        'console_scripts': [
            'mood_broker = mood_broker.mood_broker:main',
        ],
    },
)
